"""
Rashid AI service - handles conversation logic and AI integration
"""

import logging
import time
from django.conf import settings
from django.utils import timezone
from apps.intelligence.career_ai import career_ai_service as bedrock_service

from .brain import composer as brain
from .brain.composer import compose as brain_compose
from .models import RashidConfig, RashidConversation, RashidMessage, RashidProfile, RashidUsage

logger = logging.getLogger(__name__)

# Shown before canned replies when the AI model is not available (CAR-019).
# One language per reply, no brackets or slash (UX judge, PR #10): Arabic when
# the user wrote Arabic, English otherwise.
FALLBACK_LABEL_AR = "رد تلقائي: رشيد غير متاح الآن.\n"
FALLBACK_LABEL_EN = "Automatic reply: Rashid is unavailable right now.\n"
# Brain mode: the reply is built from the knowledge base, so the label says that.
KB_LABEL_AR = "رد من قاعدة المعرفة: نموذج الذكاء الاصطناعي غير متاح الآن.\n"
KB_LABEL_EN = "Answer from the knowledge base: the AI model is not available right now.\n"
FALLBACK_LABELS = (FALLBACK_LABEL_AR, FALLBACK_LABEL_EN, KB_LABEL_AR, KB_LABEL_EN)


def _has_arabic(text: str, ui_language: str = "") -> bool:
    """True when Rashid should answer in Arabic (see brain/language.py: message language, then the UI)."""
    from .brain.language import detect

    return detect(text, ui_language) == "ar"


def fallback_label(user_message: str, language: str = "") -> str:
    ar = language == "ar" if language else _has_arabic(user_message)
    return FALLBACK_LABEL_AR if ar else FALLBACK_LABEL_EN


def strip_fallback_label(text: str) -> str:
    """Keep the label out of the model context (UX/Engineering hand-off)."""
    for label in FALLBACK_LABELS:
        if text.startswith(label):
            return text[len(label):]
    return text


def estimate_tokens(text: str) -> int:
    """Estimated token count (Arabic counted at ~2.25 chars per token, the rest at 4). Used only where the
    provider reports no usage; see apps/intelligence/gateway/tokens.py."""
    from apps.intelligence.gateway.tokens import estimate_tokens as _estimate

    return _estimate(text)


class Reply(str):
    """A reply text that also carries its validated `emotion` (spec 11 R18), or None while the feature is off.

    It is a plain `str` everywhere (compare, store, send, join), so every caller and test that treats a reply as text
    keeps working; only code that wants the face reads `.emotion`."""

    emotion: str | None = None

    def __new__(cls, text: str, emotion: str | None = None):
        obj = super().__new__(cls, text)
        obj.emotion = emotion
        return obj


def emotion_of(reply) -> str | None:
    """The emotion of a reply, or None (a plain string, a mock, or the feature being off)."""
    value = getattr(reply, "emotion", None)
    return value if isinstance(value, str) else None


class RashidService:
    """Core Rashid AI service"""

    def __init__(self):
        self._config = None

    @property
    def config(self):
        if self._config is None:
            self._config = self._get_config()
        return self._config

    def _get_config(self):
        """Get or create Rashid configuration"""
        config = RashidConfig.objects.first()
        if not config:
            config = RashidConfig.objects.create(pk=1)
        return config

    def instructions_text(self) -> str:
        """The fixed part of Rashid's instructions (what must never be repeated to a user)."""
        from apps.intelligence.untrusted import UNTRUSTED_RULE, UNTRUSTED_RULE_AR

        return "\n".join([self.config.system_prompt or "", self.config.dialect_config or "", UNTRUSTED_RULE,
                           UNTRUSTED_RULE_AR])

    def get_system_prompt(self, user=None, conversation=None):
        """Build system prompt with context"""
        base_prompt = self.config.system_prompt
        
        # Add dialect configuration
        dialect_config = self.config.dialect_config
        
        # Build user context if available
        user_context = self._build_user_context(user) if user else "لا توجد معلومات عن المستخدم بعد."
        
        # Build conversation context
        conv_context = ""
        if conversation:
            conv_context = self._format_conversation_context(conversation)
        
        system_prompt = f"""{base_prompt}

{dialect_config}

---
معلومات المستخدم:
{user_context}
"""
        
        if conv_context:
            system_prompt += f"""
سياق المحادثة:
{conv_context}
"""
        from apps.intelligence.untrusted import UNTRUSTED_RULE, UNTRUSTED_RULE_AR

        return system_prompt + "\n" + UNTRUSTED_RULE + "\n" + UNTRUSTED_RULE_AR

    def _build_user_context(self, user):
        """Build user context summary from their profile and Career Brain"""
        try:
            profile = getattr(user, 'rashid_profile', None)
            
            # Try to get Career Brain first (higher confidence data)
            career_brain = getattr(user, 'career_brain', None)
            
            context_parts = []
            
            # Use Career Brain if available and has good confidence
            if career_brain and career_brain.confidence_score >= 0.3:
                # Skills from Career Brain
                if career_brain.skills and career_brain.skills.get("items"):
                    skills = career_brain.skills["items"][:10]
                    skills_str = ', '.join([s.get("name", "") for s in skills if s.get("name")])
                    if skills_str:
                        context_parts.append(f"- المهارات: {skills_str}")
                
                # Goals from Career Brain
                if career_brain.goals:
                    active_goals = [g for g in career_brain.goals if g.get("status") == "active"][:3]
                    if active_goals:
                        goals_str = ', '.join([g.get("title", "") for g in active_goals])
                        context_parts.append(f"- الأهداف: {goals_str}")
                
                # Preferences from Career Brain
                if career_brain.preferences:
                    pref_parts = []
                    if career_brain.preferences.get("open_to_remote"):
                        pref_parts.append("عن بُعد")
                    if career_brain.preferences.get("target_locations"):
                        locs = career_brain.preferences["target_locations"][:2]
                        pref_parts.append(f"المواقع: {', '.join(locs)}")
                    if pref_parts:
                        context_parts.append(f"- التفضيلات: {', '.join(pref_parts)}")
                
                # AI Observations from Career Brain
                if career_brain.ai_observations and career_brain.ai_observations.get("key_insights"):
                    insights = career_brain.ai_observations["key_insights"][:2]
                    context_parts.append(f"- ملاحظات الذكاء الاصطناعي: {'؛ '.join(insights)}")
                
                # History Summary from Career Brain
                if career_brain.history_summary:
                    exps = career_brain.history_summary.get("experiences") or []
                    if exps:
                        # Previously this printed len(exps[:2]) as "years", so every user with
                        # two or more roles was described as having "2 years" (audit CAR-018).
                        # Report the roles themselves; never invent a years figure.
                        # Titles come from CV text: force str, one line, at most
                        # 60 characters before they enter the prompt (J2-1).
                        roles = [
                            " ".join(str(e.get("title") or e.get("role") or "").split())[:60]
                            for e in exps[:3]
                            if isinstance(e, dict)
                        ]
                        roles = [r for r in roles if r]
                        line = f"- الخبرات السابقة: {len(exps)} وظيفة"
                        if roles:
                            line += f" ({', '.join(roles)})"
                        context_parts.append(line)
                
                # Learning from Career Brain
                if career_brain.learning and career_brain.learning.get("completed"):
                    completed = career_brain.learning["completed"][:3]
                    if completed:
                        topics = [c.get("title", "") for c in completed]
                        context_parts.append(f"- التعلم الحديث: {', '.join(topics)}")
                
                return '\n'.join(context_parts) if context_parts else "لا توجد معلومات مفصلة عن المستخدم بعد."
            
            # Fallback to Rashid profile if Career Brain is not available or has low confidence
            if not profile:
                return "لا توجد معلومات مفصلة عن المستخدم بعد."
            
            if profile.current_role:
                context_parts.append(f"- الوظيفة الحالية: {profile.current_role}")
            
            if profile.experience_level:
                context_parts.append(f"- مستوى الخبرة: {profile.experience_level}")
            
            if profile.target_role:
                context_parts.append(f"- الوظيفة المستهدفة: {profile.target_role}")
            
            if profile.skills:
                skills_str = ', '.join(profile.skills[:5]) if isinstance(profile.skills, list) else str(profile.skills)[:200]
                context_parts.append(f"- المهارات: {skills_str}")
            
            if profile.current_situation:
                context_parts.append(f"- الوضع الحالي: {profile.current_situation}")
            
            return '\n'.join(context_parts) if context_parts else "لا توجد معلومات مفصلة عن المستخدم بعد."
        
        except Exception as e:
            logger.error(f"Error building user context: {e}")
            return "لا توجد معلومات مفصلة عن المستخدم بعد."

    def _format_conversation_context(self, conversation):
        """Format conversation context data"""
        mode_names = {
            'general': 'محادثة عامة',
            'career_path': 'تخطيط المسار المهني',
            'cv_review': 'مراجعة السيرة الذاتية',
            'linkedin': 'تحسين لينكد إن',
            'cover_letter': 'كتابة خطاب التقديم',
            'interview_prep': 'التحضير للمقابلة',
            'course_advisor': 'استشارة الدورات التدريبية',
            'salary_negotiation': 'التفاوض على الراتب',
        }
        
        context = f"نوع المحادثة: {mode_names.get(conversation.mode, conversation.mode)}"
        
        if conversation.job:
            context += f"\nالوظيفة قيد المناقشة: {conversation.job.title} في {conversation.job.company_name}"
        
        return context

    def get_conversation_history(self, conversation, limit=10):
        """Get recent conversation history for context"""
        messages = conversation.messages.all().order_by('-created_at')[:limit]
        messages = list(reversed(messages))
        
        history = []
        for msg in messages:
            content = msg.content  # Decrypted automatically by encrypted field
            if msg.role == 'assistant':
                content = strip_fallback_label(content)
            history.append({
                'role': msg.role,
                'content': content,
            })
        
        return history

    def check_token_limit(self, user):
        """Check if user has exceeded daily token limit"""
        today = timezone.now().date()
        usage, _ = RashidUsage.objects.get_or_create(
            user=user,
            date=today,
            defaults={'tokens_used': 0}
        )
        
        return usage.tokens_used < self.config.daily_token_limit

    def record_token_usage(self, user, tokens_used):
        """Record token usage for rate limiting"""
        today = timezone.now().date()
        usage, _ = RashidUsage.objects.get_or_create(
            user=user,
            date=today,
            defaults={'tokens_used': 0}
        )
        usage.tokens_used += tokens_used
        usage.save()

    @staticmethod
    def _emotion_on(user) -> bool:
        """The reply `emotion` field is part of the `rashid_reactions` feature: OFF means no field and no prompt line."""
        try:
            from . import reactions

            return bool(reactions.entitled(user, reactions.SWITCH))
        except Exception:
            logger.warning("Rashid emotion switch check failed; the field stays off", exc_info=True)
            return False

    def generate_response(self, conversation, user_message, ui_language: str = ""):
        """
        Generate Rashid's response to user message
        
        Args:
            conversation: RashidConversation instance
            user_message: User's message text
        
        Returns:
            str: Rashid's response (a `Reply`: text plus `.emotion`, None while `rashid_reactions` is off)
        """
        start_time = time.time()
        
        # Check token limit
        from .brain.language import detect, text as fixed_text

        lang = detect(user_message, ui_language)
        emotion_on = self._emotion_on(conversation.user)
        if not self.check_token_limit(conversation.user):
            return Reply(fixed_text("daily_limit", lang), "empathetic" if emotion_on else None)
        
        # Save user message
        user_msg = RashidMessage.objects.create(
            conversation=conversation,
            role='user',
            content=user_message,
            tokens_used=estimate_tokens(user_message)
        )
        
        # Build prompt
        system_prompt = self.get_system_prompt(
            user=conversation.user,
            conversation=conversation
        )
        turn = brain_compose(conversation.user, user_message, conversation.mode, language=lang)
        from .brain.language import reply_directive

        # last, so it overrides any stored dialect setting: Arabic (any dialect) in, clear Arabic out
        system_prompt += turn.prompt_extra + reply_directive(lang)
        if emotion_on:
            from apps.intelligence.gateway.emotion import emotion_directive

            system_prompt += emotion_directive(lang)
        conversation_history = self.get_conversation_history(conversation)
        
        # Build messages for Bedrock
        messages = []
        for hist_msg in conversation_history[:-1]:  # Exclude current message
            messages.append({
                'role': hist_msg['role'],
                'content': hist_msg['content']
            })
        
        # Current user message
        messages.append({
            'role': 'user',
            'content': user_message
        })
        
        # Call the model. With the brain on, a missing model or a failed call is answered from the knowledge
        # base (spec 05 task 5); with it off, the old fixed replies stay exactly as they were.
        served_by_model = False
        face = "neutral"  # the fixed replies set a face of their own below; a model reply may choose one
        from apps.intelligence.gateway.tokens import start_tally

        tally = start_tally()  # the provider-reported tokens of this reply's model calls (AI-09)
        brain_on = brain.brain_enabled(conversation.user)
        try:
            if self._ai_limit_reached(conversation):
                # Spec 13 R4: a plan/daily limit first gets a cheaper short answer; otherwise the limit note.
                response = self._degraded_limit_reply(conversation, user_message, brain_on, lang)
                face = "empathetic"
            elif bedrock_service.is_available and not (brain_on and not brain.model_configured()):
                try:
                    from apps.intelligence.untrusted import guard_output

                    # the fixed instructions only: the reply may quote the user's own profile and the cited guides
                    response = guard_output(self._invoke_bedrock(system_prompt, messages, user=conversation.user),
                                            self.instructions_text(), lang)
                    served_by_model = True
                    response = turn.with_sources(response)
                except Exception as exc:
                    from apps.intelligence.gateway import AIBudgetExceeded

                    if isinstance(exc, AIBudgetExceeded):
                        response = self._limit_reply(conversation, user_message, brain_on, lang, exc)
                        face = "empathetic"
                    elif not brain_on:
                        raise
                    else:
                        logger.exception("Rashid model call failed; answering from the knowledge base")
                        response = self._kb_reply(conversation, user_message, lang)
            elif brain_on:
                response = self._kb_reply(conversation, user_message, lang)
            else:
                # Fallback when the AI model is not available. It is labelled,
                # so it is never shown as if Rashid had answered (CAR-019).
                response = fallback_label(user_message, lang) + self._get_fallback_response(user_message, lang)

        except Exception as e:
            logger.error(f"Bedrock error: {e}")
            face = "concerned"
            # Check if circuit breaker is open
            if "circuit breaker" in str(e).lower():
                response = fixed_text("server_busy", lang)
            else:
                response = fixed_text("technical_error", lang)

        # The emotion tag is always cut out of the text (a person never sees it). Its name counts only when the
        # reply came from the model; the gateway checks the name against the fixed list.
        from apps.intelligence.gateway.emotion import split_emotion_tag

        response, tagged = split_emotion_tag(response)
        if served_by_model and tagged:
            face = tagged

        # Calculate latency
        latency_ms = int((time.time() - start_time) * 1000)
        
        # Tokens used: the provider's numbers when the gateway recorded them, else a per-script estimate.
        # Canned and error replies cost the user nothing.
        if served_by_model and tally.total:
            input_tokens, output_tokens = tally.tokens_in, tally.tokens_out
        else:
            # what the model was sent: system prompt, history and the new message (not only the new message)
            sent = "\n".join([system_prompt] + [m["content"] for m in messages])
            input_tokens = estimate_tokens(sent) if served_by_model else 0
            output_tokens = estimate_tokens(response) if served_by_model else 0
        total_tokens = input_tokens + output_tokens
        
        # Save assistant message
        RashidMessage.objects.create(
            conversation=conversation,
            role='assistant',
            content=response,
            tokens_used=output_tokens
        )
        
        # Update conversation
        conversation.updated_at = timezone.now()
        conversation.save()
        
        # Record token usage (only real model replies count against the daily cap)
        if served_by_model:
            self.record_token_usage(conversation.user, total_tokens)
        
        return Reply(response, face if emotion_on else None)

    def reply_safely(self, conversation, user_message, ui_language: str = ""):
        """generate_response that never raises: the chat WebSocket and REST always get a useful answer.

        With no model, or any failure, the answer comes from the knowledge base and rules with an EN/AR note
        that the AI model is off (Rashid brain on), or the labelled fixed reply (brain off). Never a 500.
        """
        from .brain.language import detect

        lang = detect(user_message, ui_language)
        try:
            return self.generate_response(conversation, user_message, ui_language)
        except Exception:
            logger.exception("Rashid reply failed; answering without the model")
        try:
            if brain.brain_enabled(conversation.user):
                text = self._kb_reply(conversation, user_message, lang)
            else:
                text = fallback_label(user_message, lang) + self._get_fallback_response(user_message, lang)
        except Exception:
            logger.exception("Rashid knowledge reply failed too")
            text = (KB_LABEL_AR if lang == "ar" else KB_LABEL_EN).strip()
        try:
            RashidMessage.objects.create(conversation=conversation, role="assistant", content=text, tokens_used=0)
        except Exception:
            logger.warning("Could not store the fallback reply", exc_info=True)
        return Reply(text, "concerned" if self._emotion_on(conversation.user) else None)

    def _ai_limit_reached(self, conversation) -> bool:
        from apps.intelligence.gateway import budget

        try:
            return (budget.reached("rashid_agent", conversation.user_id)
                    or budget.reached("rashid_chat", conversation.user_id))
        except Exception:
            # Fail closed: a limit-check failure must not turn into unlimited AI.
            logger.error("rashid_limit_check_failed", exc_info=True)
            return True

    def _degraded_limit_reply(self, conversation, user_message, brain_on: bool, lang: str = "") -> str:
        from apps.intelligence.gateway import AIBudgetExceeded, limits

        lang = lang or ("ar" if _has_arabic(user_message) else "en")
        outcome = limits.degraded_answer(conversation.user_id, user_message, lang)
        if hasattr(outcome, "content"):
            return outcome.content
        return self._limit_reply(conversation, user_message, brain_on, lang,
                                 outcome if isinstance(outcome, AIBudgetExceeded) else None)

    def _limit_reply(self, conversation, user_message, brain_on: bool, lang: str = "", exc=None) -> str:
        from apps.intelligence.gateway import limits

        lang = lang or ("ar" if _has_arabic(user_message) else "en")
        notes = getattr(exc, "notes", None)
        note = notes.get(lang, notes["en"]) if notes else limits.note_for(conversation.user_id, lang)
        if brain_on:
            return note + brain.offline_answer(conversation.user, user_message, conversation.mode, language=lang)
        return note + self._get_fallback_response(user_message, lang)

    def _kb_reply(self, conversation, user_message, lang: str = ""):
        lang = lang or ("ar" if _has_arabic(user_message) else "en")
        label = KB_LABEL_AR if lang == "ar" else KB_LABEL_EN
        return label + brain.offline_answer(conversation.user, user_message, conversation.mode, language=lang)

    def _invoke_bedrock(self, system_prompt, messages, user=None):
        """Invoke Bedrock via the pydantic-ai tool-calling agent, falling
        back to raw invoke_model if the agent layer is unavailable."""
        # CV text pasted into the chat must not reach an outside model with contact data or ID numbers (CAR-017).
        from apps.intelligence.pii import redact_pii

        messages = [{**m, "content": redact_pii(m["content"])} for m in messages]
        if not self._agent_supports_route():
            # A provider the tool-calling agent cannot run on: the plain gateway call serves the reply
            # on the admin's route.
            return self._invoke_bedrock_raw(system_prompt, messages, user)
        try:
            return self._invoke_via_agent(system_prompt, messages, user)
        except ImportError:
            logger.info("pydantic-ai agent unavailable, falling back to raw Bedrock")
        except Exception as e:
            logger.warning("Agent call failed (%s), falling back to raw Bedrock", e)

        return self._invoke_bedrock_raw(system_prompt, messages, user)

    @staticmethod
    def _agent_supports_route():
        """True when the agent can run on the admin's chat route: Bedrock, Anthropic, OpenAI-compatible, Google."""
        from apps.intelligence import gateway
        from apps.intelligence.gateway.http_agent_model import supports

        if not gateway.enabled():
            return True
        route = gateway.resolve("chat")
        return route is None or route.provider == "bedrock" or supports(route.provider)

    def _invoke_via_agent(self, system_prompt, messages, user=None):
        """Call the pydantic-ai Rashid agent with tool-calling support."""
        import asyncio
        from apps.intelligence.agent import get_rashid_agent, PlatformDeps
        from pydantic_ai.messages import (
            ModelRequest, ModelResponse, UserPromptPart, TextPart,
        )

        agent = get_rashid_agent()

        from .brain.language import detect

        deps = PlatformDeps(
            user_id=user.id if user else None,
            user_email=user.email if user else "",
            user_name=getattr(user, "full_name", "") if user else "",
            # the agent's own instructions in the user's language (Arabic replies in clear MSA)
            language=detect(messages[-1]["content"] if messages else ""),
        )

        history = []
        for msg in messages[:-1]:
            if msg["role"] == "user":
                history.append(ModelRequest(parts=[UserPromptPart(content=msg["content"])]))
            else:
                history.append(ModelResponse(parts=[TextPart(content=msg["content"])]))

        last_msg = messages[-1]["content"] if messages else ""
        from apps.intelligence.agent import carried_taint, remember_taint
        from apps.intelligence.untrusted import LinkChecked

        # SEC-28: untrusted data read in an earlier turn keeps changing tools closed unless this message asks for them
        deps.user_message = last_msg
        deps.carried_untrusted = carried_taint(deps.user_id, history)

        from apps.intelligence.gateway.agent_usage import acting_for, record_run

        user_id = user.id if user else None
        started = time.time()
        loop = asyncio.new_event_loop()
        try:
            with acting_for(user_id=user_id):  # the agent's usage rows carry this user
                result = loop.run_until_complete(
                    agent.run(
                        last_msg,
                        deps=deps,
                        message_history=history if history else None,
                        instructions=system_prompt,
                    )
                )
        finally:
            loop.close()

        record_run(agent, result, task="chat", feature="rashid_agent", user_id=user_id,
                   latency_ms=int((time.time() - started) * 1000))
        self._track_agent_usage(result, user)
        remember_taint(deps)
        reply = LinkChecked(result.output.strip())
        reply.allowed_urls = frozenset(deps.tool_urls)  # the caller's guard_output keeps these links
        return reply

    def _track_agent_usage(self, result, user):
        """Emit an EventLog entry for the agent call's cost."""
        try:
            from apps.events.emitter import emit
            from apps.events.types import AI_MODEL_CALLED
            from apps.intelligence.bedrock_plugin import MODEL_COSTS, MODEL_ALIASES
            from django.conf import settings

            usage = result.usage if hasattr(result, "usage") else None
            tokens_in = getattr(usage, "input_tokens", 0) if usage else 0
            tokens_out = getattr(usage, "output_tokens", 0) if usage else 0

            model_alias = getattr(settings, "RASHID_MODEL", "sonnet")
            model_id = MODEL_ALIASES.get(model_alias, "")
            rates = MODEL_COSTS.get(model_id, {"input_per_1k": 0.003, "output_per_1k": 0.015})
            cost = round(
                (tokens_in / 1000) * rates["input_per_1k"]
                + (tokens_out / 1000) * rates["output_per_1k"],
                6,
            )

            emit(
                event_type=AI_MODEL_CALLED,
                category="ai",
                user=user,
                target_type="model",
                target_id=model_id,
                data={
                    "model": model_id,
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "cost_usd": cost,
                    "user_id": user.id if user else None,
                    "operation": "chat",
                    "agent": "rashid_pydantic_ai",
                },
            )
        except Exception:
            # Cost tracking must never break a reply, but a silent failure hides AI spend
            # from the admin AI-costs dashboard (audit CAR-016).
            logger.exception("Failed to record Rashid agent usage")

    def _invoke_bedrock_raw(self, system_prompt, messages, user=None):
        """Plain gateway call (no tool-calling), charged to the user under feature rashid_chat."""
        full_prompt = ""
        for msg in messages:
            if msg["role"] == "user":
                full_prompt += f"\n\nHuman: {msg['content']}"
            else:
                full_prompt += f"\n\nAssistant: {msg['content']}"

        response = bedrock_service.invoke_model(
            prompt=full_prompt,
            system_prompt=system_prompt,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            user=user,
            operation="rashid_chat",
        )
        return response.strip()

    def _get_fallback_response(self, user_message, lang: str = ""):
        """Fallback response when Bedrock is not available"""
        # Simple pattern matching for common queries
        from .brain.knowledge import normalise
        from .brain.language import detect, text as fixed_text

        lang = lang or detect(user_message)
        user_lower = normalise(user_message)
        topics = (
            ("fallback_greeting", ['اهلا', 'مرحبا', 'السلام', 'hi', 'hello']),
            ("fallback_cv", ['سيره', 'cv', 'resume', 'الذاتيه', 'سي في']),
            ("fallback_interview", ['مقابله', 'interview', 'انترفيو']),
            ("fallback_job", ['وظيفه', 'job', 'شغل', 'عمل']),
        )
        for key, words in topics:
            if any(word in user_lower for word in words):
                return fixed_text(key, lang)
        return fixed_text("fallback_general", lang)

    def create_or_get_profile(self, user):
        """Get or create Rashid profile for user"""
        profile, created = RashidProfile.objects.get_or_create(
            user=user,
            defaults={
                'experience_level': '',
                'current_role': '',
                'target_role': '',
                'skills': [],
                'onboarding_complete': False,
                'onboarding_step': 0
            }
        )
        return profile

    def start_conversation(self, user, mode='general', job=None):
        """Start a new conversation"""
        conversation = RashidConversation.objects.create(
            user=user,
            mode=mode,
            job=job
        )
        return conversation

    def get_greeting(self, user, language: str = "ar"):
        """Personalised greeting in the UI language (Arabic by default, as before)."""
        from .brain.language import text as fixed_text

        profile = self.create_or_get_profile(user)
        return fixed_text("greeting_returning" if profile.onboarding_complete else "greeting_new",
                          "en" if (language or "")[:2] == "en" else "ar")


# Singleton instance
rashid_service = RashidService()
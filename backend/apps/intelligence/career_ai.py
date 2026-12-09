"""
Career AI Service — business logic for AI-powered career features.

Provides CV parsing, job matching, salary guidance, interview questions,
and candidate ranking using the centralized intelligence service.
"""

import json
import logging

from django.conf import settings

from apps.intelligence.untrusted import data_block, data_json

logger = logging.getLogger(__name__)


def _build_operation_task_map():
    """Map operation labels to router TaskTypes (lazy — router import optional)."""
    try:
        from apps.intelligence.model_router import TaskType
    except Exception:
        return {}
    return {
        "cv_parsing": TaskType.CV_PARSING,
        "job_matching": TaskType.JOB_MATCHING,
        "salary_guidance": TaskType.RESEARCH,
        "interview_prep": TaskType.INTERVIEW_PREP,
        "interview_eval": TaskType.INTERVIEW_PREP,
        "ranking": TaskType.RANKING,
        "assessment_feedback": TaskType.SUMMARY,
        # go-live rule 2 matrix: every caller now names its operation, so it gets its own route, budget,
        # usage rows and credit weight instead of "unknown"
        "cover_letter": TaskType.COVER_LETTER,
        "cv_tailor": TaskType.SKILL_ANALYSIS,
        "cv_review": TaskType.SKILL_ANALYSIS,
        "career_brain": TaskType.SKILL_ANALYSIS,
        "skill_extraction": TaskType.EXTRACTION,
        "linkedin_optimizer": TaskType.CONTENT_GENERATION,
        "course_advisor": TaskType.CONTENT_GENERATION,
        "rashid_proactive": TaskType.CHAT,
    }


_OPERATION_TASK_MAP = _build_operation_task_map()

# Operations that need the strongest reasoning (gateway task "reasoning").
_REASONING_OPERATIONS = frozenset({"job_matching", "salary_guidance", "interview_eval", "ranking", "assessment_feedback"})


class CareerAIService:
    """AI-powered career services backed by apps.intelligence."""

    def __init__(self):
        self._service = None

    @property
    def _ai(self):
        if self._service is None:
            from apps.intelligence.service import get_ai_service
            self._service = get_ai_service()
        return self._service

    @property
    def is_available(self):
        from apps.intelligence.circuit_breaker import ai_circuit_breaker
        return ai_circuit_breaker.is_available()

    def invoke_model(self, prompt, system_prompt=None, max_tokens=4096, temperature=0.3,
                     user=None, operation="", task=None, quality=None):
        """Invoke the LLM.

        When a ``task`` (model_router.TaskType) is supplied, model selection and
        default max_tokens/temperature are delegated to the centralized model
        router (quality-first, then cost, admin-overridable). When omitted, the
        historical default (sonnet) is preserved for backward compatibility.
        """
        from apps.intelligence.llm_plugin import LLMRequest

        model_alias = "sonnet"
        # If no explicit task was passed, derive it from the operation label so
        # existing callers get centralized routing without call-site changes.
        if task is None and operation:
            task = _OPERATION_TASK_MAP.get(operation)
        if task is not None:
            try:
                from apps.intelligence.model_router import select_model, QualityLevel
                sel = select_model(task, quality or QualityLevel.BALANCED)
                model_alias = sel.model_alias
                # Router-provided defaults only fill unset call-site values.
                if max_tokens == 4096:
                    max_tokens = sel.max_tokens
            except Exception:
                # Never let routing break a real AI call — fall back to sonnet.
                model_alias = "sonnet"

        from apps.intelligence.untrusted import with_rule

        request = LLMRequest(
            prompt=prompt,
            system_prompt=with_rule(system_prompt),  # SEC-28: every prompt through here carries the data rule
            model=model_alias,
            max_tokens=max_tokens,
            temperature=temperature,
            user_id=getattr(user, 'id', None) if user else None,
            operation=operation,
            # Gateway task: judgement-heavy operations use the admin's "reasoning" route;
            # the rest follow the model alias (haiku -> fast, sonnet -> chat).
            task="reasoning" if operation in _REASONING_OPERATIONS else "",
        )
        response = self._ai.generate(request)

        if response.metadata and response.metadata.get("budget_exceeded"):
            from apps.intelligence.gateway import AIBudgetExceeded

            raise AIBudgetExceeded(operation or "global", "")  # callers show their no-AI fallback
        if response.metadata and response.metadata.get("is_fallback"):
            raise RuntimeError("AI service temporarily unavailable")

        return response.content

    def parse_cv(self, cv_text):
        system_prompt = """You are an expert CV parser. Extract structured information from the provided CV text.

Return a JSON object with the following structure:
{
  "personal": {
    "name": "Full name",
    "email": "email@example.com",
    "phone": "phone number",
    "location": "City, Country",
    "linkedin": "LinkedIn URL",
    "portfolio": "Portfolio/website URL",
    "summary": "Professional summary"
  },
  "experience": [
    {
      "title": "Job title",
      "company": "Company name",
      "location": "Location",
      "start_date": "YYYY-MM",
      "end_date": "YYYY-MM or 'Present'",
      "description": "Job description and achievements"
    }
  ],
  "education": [
    {
      "degree": "Degree type and field",
      "institution": "Institution name",
      "location": "Location",
      "start_date": "YYYY-MM",
      "end_date": "YYYY-MM",
      "gpa": "GPA if mentioned"
    }
  ],
  "skills": {
    "technical": ["List of technical skills"],
    "languages": [{"language": "English", "level": "Native/Fluent/Professional/Basic"}],
    "soft_skills": ["List of soft skills"]
  },
  "certifications": [
    {
      "name": "Certification name",
      "issuer": "Issuing organization",
      "date": "YYYY-MM",
      "credential_id": "ID if provided"
    }
  ],
  "projects": [
    {
      "name": "Project name",
      "description": "Brief description",
      "technologies": ["Tech stack"],
      "url": "Project URL if available"
    }
  ]
}

Important:
- Extract all available information
- Use null for missing fields
- Normalize date formats to YYYY-MM
- Clean up formatting and special characters
- Infer information only when clearly evident
"""

        # P1 (CAR-017): the model sees redacted text; contact fields are
        # filled from the original text locally after the parse.
        from apps.intelligence.pii import extract_contacts, redact_pii
        from apps.intelligence.untrusted import data_block

        contacts = extract_contacts(cv_text)
        prompt = f"""Parse this CV and extract structured information:

{data_block("cv", redact_pii(cv_text))}

Return ONLY the JSON object, no additional text."""

        try:
            response = self.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=8000,
                temperature=0.1,
                operation="cv_parsing",
            )

            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            json_str = response[json_start:json_end]
            parsed = json.loads(json_str)
            if isinstance(parsed, dict):
                personal = parsed.get("personal")
                if not isinstance(personal, dict):
                    personal = parsed["personal"] = {}
                personal["email"] = contacts["email"]
                personal["phone"] = contacts["phone"]
            return parsed

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from AI response: {e}")
            raise ValueError("Failed to parse CV - invalid JSON response")
        except Exception as e:
            logger.error(f"Error parsing CV: {e}")
            raise

    def calculate_match_score(self, profile_data, job_data):
        if not self.is_available:
            return self._basic_match_score(profile_data, job_data)

        system_prompt = """You are an expert job matching AI. Analyze how well a candidate's profile matches a job posting.

Evaluate across these dimensions:
- Skills match (40%): Required skills vs candidate skills
- Experience match (25%): Years and relevance of experience
- Education match (15%): Required vs actual education level
- Location match (10%): Location preferences and job location
- Cultural fit (10%): Job description vs candidate profile alignment

Return JSON:
{
  "overall_score": 85,
  "breakdown": {
    "skills": {"score": 90, "reasoning": "Strong match with 8/10 required skills"},
    "experience": {"score": 80, "reasoning": "Has 5 years, job requires 3-5 years"},
    "education": {"score": 100, "reasoning": "BS in Computer Science matches requirement"},
    "location": {"score": 50, "reasoning": "Open to relocation but prefers remote"},
    "cultural_fit": {"score": 85, "reasoning": "Strong alignment with company values"}
  },
  "strengths": ["Excellent Python skills", "Relevant industry experience"],
  "gaps": ["Missing AWS certification", "Limited management experience"],
  "recommendation": "Strong candidate - recommended for interview"
}
"""

        prompt = f"""Analyze this job match:

CANDIDATE PROFILE:
{data_json("candidate_profile", profile_data)}

JOB POSTING:
{data_json("job_post", job_data)}

Provide match score and detailed analysis."""

        try:
            response = self.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=2000,
                temperature=0.2,
                operation="job_matching",
            )

            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            json_str = response[json_start:json_end]
            return json.loads(json_str)

        except Exception as e:
            logger.error(f"Error calculating match score: {e}")
            return self._basic_match_score(profile_data, job_data)

    def _basic_match_score(self, profile_data, job_data):
        score = 0
        breakdown = {}

        profile_skills = set(s.lower() for s in profile_data.get('skills', []))
        job_skills = set(s.lower() for s in job_data.get('required_skills', []))
        if job_skills:
            skill_match = len(profile_skills & job_skills) / len(job_skills)
            breakdown['skills'] = {
                'score': int(skill_match * 100),
                'reasoning': f"Matched {len(profile_skills & job_skills)}/{len(job_skills)} required skills"
            }
            score += skill_match * 40

        profile_exp = profile_data.get('experience_years', 0)
        job_exp = job_data.get('experience_level', '')
        exp_map = {'entry': 1, 'junior': 2, 'mid': 4, 'senior': 6, 'lead': 8, 'executive': 10}
        required_exp = exp_map.get(job_exp.lower(), 0)
        if profile_exp >= required_exp:
            score += 25
            breakdown['experience'] = {'score': 100, 'reasoning': f"Has {profile_exp} years, requires {required_exp}+"}
        else:
            exp_score = int((profile_exp / required_exp) * 100) if required_exp else 100
            score += (exp_score / 100) * 25
            breakdown['experience'] = {'score': exp_score, 'reasoning': f"Has {profile_exp} years, requires {required_exp}+"}

        breakdown['education'] = {'score': 80, 'reasoning': 'Education requirements not specified'}
        score += 12
        breakdown['location'] = {'score': 50, 'reasoning': 'Location not evaluated'}
        breakdown['cultural_fit'] = {'score': 70, 'reasoning': 'Based on profile alignment'}
        score += 7

        return {
            'overall_score': int(min(score, 100)),
            'breakdown': breakdown,
            'strengths': list(profile_skills & job_skills) if job_skills else [],
            'gaps': list(job_skills - profile_skills) if job_skills else [],
            'recommendation': 'Candidate profile analyzed'
        }

    def calculate_salary_guidance(self, profile_data, job_data):
        system_prompt = """You are an expert salary negotiation advisor. Analyze the job posting and candidate profile
to provide salary guidance.

Return JSON:
{
  "min_salary": 80000,
  "target_salary": 95000,
  "max_salary": 110000,
  "currency": "USD",
  "confidence": 0.85,
  "reasoning": "Based on 5 years experience and market data...",
  "negotiation_tips": ["Highlight your AWS certification", "Mention your leadership experience"],
  "market_comparison": {
    "local_average": 85000,
    "industry_average": 92000,
    "experience_adjustment": "+15%"
  }
}
"""

        prompt = f"""Provide salary guidance for this candidate applying to this job:

CANDIDATE PROFILE:
{data_json("candidate_profile", profile_data)}

JOB POSTING:
{data_json("job_post", job_data)}

Provide salary guidance with reasoning and negotiation tips."""

        try:
            response = self.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=1500,
                temperature=0.2,
                operation="salary_guidance",
            )

            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            json_str = response[json_start:json_end]
            return json.loads(json_str)

        except Exception as e:
            logger.error(f"Error calculating salary guidance: {e}")
            return self._basic_salary_guidance(profile_data, job_data)

    def _basic_salary_guidance(self, profile_data, job_data):
        job_salary_min = job_data.get('salary_min')
        job_salary_max = job_data.get('salary_max')
        currency = job_data.get('salary_currency', 'USD')

        if job_salary_min and job_salary_max:
            target = (job_salary_min + job_salary_max) / 2
            return {
                'min_salary': int(job_salary_min * 0.9),
                'target_salary': int(target),
                'max_salary': int(job_salary_max * 1.1),
                'currency': currency,
                'confidence': 0.5,
                'reasoning': 'Based on job posting salary range',
                'negotiation_tips': ['Research market rates', 'Consider benefits package'],
                'market_comparison': {
                    'local_average': int(target),
                    'industry_average': int(target),
                    'experience_adjustment': '0%'
                }
            }

        return {
            'min_salary': None,
            'target_salary': None,
            'max_salary': None,
            'currency': currency,
            'confidence': 0.3,
            'reasoning': 'No salary range provided in job posting',
            'negotiation_tips': ['Ask about salary range in interview'],
            'market_comparison': {
                'local_average': None,
                'industry_average': None,
                'experience_adjustment': None
            }
        }

    def generate_interview_questions(self, role, experience_level, interview_type='technical'):
        system_prompt = """You are an expert interviewer. Generate relevant interview questions based on the role,
experience level, and interview type.

Return JSON:
{
  "questions": [
    {
      "question": "Question text",
      "type": "technical|behavioral|coding",
      "difficulty": "junior|mid|senior|lead",
      "evaluation_criteria": ["What to look for in a good answer"],
      "red_flags": ["Signs of a weak answer"]
    }
  ],
  "total_questions": 5,
  "estimated_duration_minutes": 30,
  "preparation_tips": ["Tips for the candidate"]
}
"""

        prompt = f"""Generate {interview_type} interview questions for a {experience_level} level {role} position.

Return ONLY the JSON object."""

        try:
            response = self.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=2000,
                temperature=0.3,
                operation="interview_prep",
            )

            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            json_str = response[json_start:json_end]
            return json.loads(json_str)

        except Exception as e:
            logger.error(f"Error generating interview questions: {e}")
            return self._basic_interview_questions(role, experience_level, interview_type)

    def _basic_interview_questions(self, role, experience_level, interview_type):
        return {
            'questions': [
                {
                    'question': f'Can you tell me about your experience with {role}?',
                    'type': 'behavioral',
                    'difficulty': experience_level,
                    'evaluation_criteria': ['Clear communication', 'Relevant experience', 'Specific examples'],
                    'red_flags': ['Vague answers', 'Lack of specific examples']
                },
                {
                    'question': 'What are your strengths and weaknesses?',
                    'type': 'behavioral',
                    'difficulty': experience_level,
                    'evaluation_criteria': ['Self-awareness', 'Honesty', 'Improvement mindset'],
                    'red_flags': ['Generic answers', 'No self-awareness']
                }
            ],
            'total_questions': 2,
            'estimated_duration_minutes': 15,
            'preparation_tips': ['Review the job description', 'Prepare STAR examples']
        }

    def evaluate_interview_response(self, question, response, role, interview_type='technical'):
        system_prompt = """You are an expert interviewer evaluator. Evaluate candidate responses to interview questions.

Return JSON:
{
  "score": 75,
  "max_score": 100,
  "breakdown": {
    "relevance": {"score": 80, "feedback": "Answer was relevant to the question"},
    "depth": {"score": 70, "feedback": "Could provide more detail"},
    "structure": {"score": 85, "feedback": "Well-structured answer"},
    "technical_accuracy": {"score": 70, "feedback": "Some technical inaccuracies"}
  },
  "strengths": ["Good communication skills", "Relevant experience"],
  "weaknesses": ["Lacked specific examples", "Some technical gaps"],
  "improvement_tips": ["Provide more specific examples", "Review technical concepts"],
  "recommendation": "Consider for next round"
}
"""

        prompt = f"""Evaluate this interview response:

INTERVIEW TYPE: {interview_type}
ROLE: {role}
QUESTION: {data_block("question", question)}
CANDIDATE RESPONSE: {data_block("candidate_answer", response)}

Provide evaluation with scores and feedback."""

        try:
            resp = self.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=1500,
                temperature=0.2,
                operation="interview_eval",
            )

            json_start = resp.find('{')
            json_end = resp.rfind('}') + 1
            json_str = resp[json_start:json_end]
            return json.loads(json_str)

        except Exception as e:
            logger.error(f"Error evaluating interview response: {e}")
            return {
                'score': 50,
                'max_score': 100,
                'breakdown': {},
                'strengths': [],
                'weaknesses': ['Evaluation failed'],
                'improvement_tips': ['Try again'],
                'recommendation': 'Review required'
            }

    def rank_candidates_for_job(self, job_data, candidate_profiles):
        system_prompt = """You are an expert recruitment assistant. Rank candidates based on their fit for a job.

Return JSON:
{
  "rankings": [
    {
      "candidate_id": 1,
      "overall_score": 85,
      "skill_match_score": 90,
      "experience_score": 80,
      "education_score": 95,
      "explanation": "Strong match with 9/10 required skills...",
      "recommendation": "High priority - schedule interview"
    }
  ],
  "total_candidates": 5,
  "top_candidate_id": 1
}
"""

        prompt = f"""Rank these candidates for the following job:

JOB POSTING:
{data_json("job_post", job_data)}

CANDIDATE PROFILES:
{data_json("candidate_profiles", candidate_profiles)}

Provide rankings with detailed explanations."""

        try:
            response = self.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=3000,
                temperature=0.2,
                operation="ranking",
            )

            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            json_str = response[json_start:json_end]
            return json.loads(json_str)

        except Exception as e:
            logger.error(f"Error ranking candidates: {e}")
            return self._basic_candidate_ranking(job_data, candidate_profiles)

    def generate_assessment_feedback(self, answers: dict, scores: dict,
                                       coding_details: dict = None, passed: bool = False,
                                       overall_score: int = 0) -> dict:
        """
        Generate AI-powered feedback for an assessment submission.

        Args:
            answers: Dict of question_id -> user answer
            scores: Dict of question_id -> score (0-100)
            coding_details: Dict of question_id -> grading result for coding questions
            passed: Whether the user passed the assessment
            overall_score: Overall percentage score

        Returns:
            Dict with strengths, weaknesses, recommendations, and summary.
        """
        # Build a summary of performance for the prompt
        total_questions = len(scores)
        high_scores = [qid for qid, s in scores.items() if s >= 80]
        low_scores = [qid for qid, s in scores.items() if s < 50]
        coding_summary = ""
        if coding_details:
            for qid, detail in coding_details.items():
                coding_summary += (
                    f"\n- Question {qid}: {detail.get('tests_passed', 0)}/{detail.get('tests_total', 0)} tests passed"
                )

        prompt = f"""You are an assessment evaluator. Analyze the following assessment results and provide feedback.

Assessment Results:
- Overall Score: {overall_score}%
- Passed: {passed}
- Total Questions: {total_questions}
- High-scoring questions (>=80%): {len(high_scores)}
- Low-scoring questions (<50%): {len(low_scores)}
{f"Coding question results:{coding_summary}" if coding_summary else ""}

Provide feedback as JSON with this structure:
{{
    "strengths": ["strength 1", "strength 2"],
    "weaknesses": ["weakness 1", "weakness 2"],
    "recommendations": ["recommendation 1", "recommendation 2"],
    "summary": "A brief overall summary of performance"
}}

Return ONLY the JSON object."""

        try:
            if not self.is_available:
                raise RuntimeError("AI service unavailable")

            response = self.invoke_model(
                prompt=prompt,
                max_tokens=800,
                temperature=0.3,
                operation="assessment_feedback",
            )

            json_start = response.find('{')
            json_end = response.rfind('}') + 1
            if json_start >= 0 and json_end > json_start:
                return json.loads(response[json_start:json_end])

            # Could not parse JSON, return basic feedback
            raise ValueError("Could not parse AI response as JSON")

        except Exception as e:
            logger.warning(f"generate_assessment_feedback AI call failed: {e}")
            # Fallback feedback
            strengths = []
            weaknesses = []
            recommendations = []

            if len(high_scores) > 0:
                strengths.append(f"Strong performance on {len(high_scores)} question(s)")
            if passed:
                strengths.append("Met the passing threshold")
            else:
                weaknesses.append("Did not meet the passing threshold")

            if len(low_scores) > 0:
                weaknesses.append(f"Struggled with {len(low_scores)} question(s)")
                recommendations.append("Review the topics of missed questions")

            if coding_details:
                any_failed = any(not d.get('passed') for d in coding_details.values())
                if any_failed:
                    recommendations.append("Practice coding challenges with test-driven approaches")
                else:
                    strengths.append("All coding challenges passed")

            if not recommendations:
                recommendations.append("Keep practicing to maintain skills")

            return {
                'strengths': strengths or ['Completed the assessment'],
                'weaknesses': weaknesses,
                'recommendations': recommendations,
                'summary': f"Score: {overall_score}%. {'Passed' if passed else 'Did not pass the assessment'}.",
            }

    def _basic_candidate_ranking(self, job_data, candidate_profiles):
        rankings = []
        for i, profile in enumerate(candidate_profiles):
            score = 50
            skills = profile.get('skills', [])
            required_skills = job_data.get('required_skills', [])

            if required_skills:
                match_count = len(set(s.lower() for s in skills) & set(s.lower() for s in required_skills))
                skill_score = (match_count / len(required_skills)) * 100
                score += skill_score * 0.4

            rankings.append({
                'candidate_id': i,
                'overall_score': min(int(score), 100),
                'skill_match_score': int(score * 0.5),
                'experience_score': int(score * 0.3),
                'education_score': int(score * 0.2),
                'explanation': 'Basic algorithm ranking',
                'recommendation': 'Review recommended'
            })

        return {
            'rankings': sorted(rankings, key=lambda x: x['overall_score'], reverse=True),
            'total_candidates': len(rankings),
            'top_candidate_id': rankings[0]['candidate_id'] if rankings else None
        }


_career_ai: CareerAIService | None = None


def get_career_ai_service() -> CareerAIService:
    global _career_ai
    if _career_ai is None:
        _career_ai = CareerAIService()
    return _career_ai


career_ai_service = get_career_ai_service()

# Backward-compat aliases
BedrockService = CareerAIService
bedrock_service = career_ai_service

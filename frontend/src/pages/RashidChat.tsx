/**
 * Rashid AI Chat Page
 * Real-time WebSocket chat with the Egyptian Arabic AI career mentor
 */

import { useState, useEffect, useRef, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Send, Loader2, Wifi, WifiOff, MessageSquare, Plus, Trash2, ChevronDown, Wrench } from 'lucide-react';
import { Layout } from '@/components/Layout';
import { Button } from '@/components/ui/button';
import { BetaBadge } from '@/components/BetaBadge';
import { useAuth } from '@/hooks/use-auth';
import { useTheme } from '@/hooks/use-theme';
import { authFetch } from '@/services/client';
import { cn } from '@/lib/utils';
import { publishReaction } from '@/lib/rashidReactions';
import ToolSelector from '@/components/rashid/ToolSelector';
import { RasheedAvatar } from '@/components/rashid/RasheedAvatar';
import { MemoryPanel } from '@/components/rashid/MemoryPanel';
import { RashidKnowsPanel } from '@/components/rashid/RashidKnowsPanel';
import { useRasheed, type RasheedExpressionName } from '@/components/rashid/rasheed-state';

import { API_V1 as API_BASE_URL } from '@/lib/api-base';

interface Message {
  id?: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
}

interface Conversation {
  id: string;
  mode: string;
  title: string;
  last_message?: {
    role: string;
    preview: string;
    timestamp: string;
  };
}

const MODES = [
  { value: 'general', label: 'General Chat', labelAr: 'محادثة عامة' },
  { value: 'career_path', label: 'Career Path', labelAr: 'المسار المهني' },
  { value: 'cv_review', label: 'CV Review', labelAr: 'مراجعة السيرة الذاتية' },
  { value: 'interview_prep', label: 'Interview Prep', labelAr: 'التحضير للمقابلة' },
  { value: 'cover_letter', label: 'Cover Letter', labelAr: 'خطاب التقديم' },
  { value: 'linkedin', label: 'LinkedIn', labelAr: 'لينكد إن' },
  { value: 'course_advisor', label: 'Course Advisor', labelAr: 'استشارة الدورات' },
  { value: 'salary_negotiation', label: 'Salary', labelAr: 'التفاوض على الراتب' },
];

export default function RashidChat() {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  const rasheed = useRasheed();
  const rasheedRef = useRef(rasheed);
  rasheedRef.current = rasheed;
  const { lang } = useTheme();
  const isAr = lang === 'ar';
  const dir = isAr ? 'rtl' : 'ltr';

  const [messages, setMessages] = useState<Message[]>([]);
  const [inputMessage, setInputMessage] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  // Below lg the sidebar overlays the chat, so it starts closed there (a 256px column overflowed 375px screens).
  const [showSidebar, setShowSidebar] = useState(
    () => typeof window === 'undefined' || !window.matchMedia || window.matchMedia('(min-width: 1024px)').matches,
  );
  const [showModeSelect, setShowModeSelect] = useState(false);
  const [selectedMode, setSelectedMode] = useState('general');
   const [showTools, setShowTools] = useState(false);

   const wsRef = useRef<WebSocket | null>(null);
   const messagesEndRef = useRef<HTMLDivElement>(null);
   const inputRef = useRef<HTMLInputElement>(null);
   const [useWebSocket, setUseWebSocket] = useState(true);
   const [connectionStatus, setConnectionStatus] = useState<'connected' | 'connecting' | 'rest' | 'error'>('connecting');
   // Chat is usable when the socket is connected OR we've fallen back to REST.
   const isConnected = connectionStatus === 'connected' || connectionStatus === 'rest';
   const [restMessages, setRestMessages] = useState<Message[]>([]);
   const [restProcessing, setRestProcessing] = useState(false);
   const restIntervalRef = useRef<NodeJS.Timeout | null>(null);

  // Redirect to login if not authenticated
  useEffect(() => {
    if (!isAuthenticated) {
      navigate('/login', { state: { from: '/app/rashid' } });
    }
  }, [isAuthenticated, navigate]);

  // Fetch conversations
  useEffect(() => {
    if (isAuthenticated) {
      fetchConversations();
    }
  }, [isAuthenticated]);

   // WebSocket connection with REST fallback
   useEffect(() => {
     if (!isAuthenticated) return;

     // Derive the WS base safely. On production (HTTPS) a hardcoded
     // ws://localhost:8000 is a mixed-content SecurityError that used to crash
     // this whole page. Prefer an explicit VITE_WS_URL, else derive wss://<host>
     // from the current origin, else fall back to localhost in dev only.
     const deriveWsBase = () => {
       const explicit = import.meta.env.VITE_WS_URL as string | undefined;
       if (explicit) return explicit.replace(/\/$/, "");
       if (typeof window !== "undefined" && window.location.protocol === "https:") {
         return `wss://${window.location.host}`;
       }
       if (typeof window !== "undefined" && window.location.hostname !== "localhost") {
         return `ws://${window.location.host}`;
       }
       return "ws://localhost:8000";
     };
     const wsBase = deriveWsBase();
     // lang: the greeting language; replies follow the language of each message (UI language breaks ties)
     const wsUrl = conversationId
       ? `${wsBase}/ws/rashid/${conversationId}/?lang=${lang}`
       : `${wsBase}/ws/rashid/?lang=${lang}`;

     // Creating the socket can throw synchronously (mixed content, bad URL).
     // Guard it so the page degrades to REST instead of hitting the error boundary.
     let ws: WebSocket;
     try {
       ws = new WebSocket(wsUrl);
     } catch (err) {
       console.warn("WebSocket unavailable, using REST fallback:", err);
       setConnectionStatus("rest");
       setUseWebSocket(false);
       return;
     }
     wsRef.current = ws;

     let wsConnected = false;
     const wsConnectTimer = setTimeout(() => {
       if (!wsConnected && !useWebSocket) {
         // WebSocket failed, switch to REST
         setConnectionStatus('rest');
         setUseWebSocket(false);
         console.log('WebSocket failed, switching to REST API');
       }
     }, 3000);

     ws.onopen = () => {
       wsConnected = true;
       clearTimeout(wsConnectTimer);
       setConnectionStatus('connected');
       setUseWebSocket(true);
       console.log('WebSocket connected');
     };

     ws.onmessage = (event) => {
       let data: any;
       try {
         data = JSON.parse(event.data);
       } catch {
         return; // ignore malformed frames instead of crashing
       }

       if (data.type === 'message') {
         // Spec 11 R18: the server checked the face name; the controller ignores any name it does not know.
         // The body state comes from the real flow (thinking while a reply is in flight), never from the model.
         rasheedRef.current.setThinking(false);
         if (typeof data.emotion === 'string') rasheedRef.current.setEmotion(data.emotion as RasheedExpressionName);
         setMessages((prev) => [
           ...prev,
           {
             role: data.role,
             content: data.content,
             timestamp: data.timestamp,
           },
         ]);
         setIsProcessing(false);
       } else if (data.type === 'message_received') {
         rasheedRef.current.setThinking(true);
         setIsProcessing(true);
       } else if (data.type === 'tool_processing') {
         setIsProcessing(true);
         setMessages((prev) => [
           ...prev,
           {
             role: 'assistant',
             content: isAr ? `جاري تنفيذ ${data.tool}...` : `Executing ${data.tool}...`,
             timestamp: new Date().toISOString(),
           },
         ]);
       } else if (data.type === 'tool_result') {
         setMessages((prev) => [
           ...prev.slice(0, -1), // Remove processing message
           {
             role: 'assistant',
             content: data.result,
             timestamp: data.timestamp,
           },
         ]);
         setIsProcessing(false);
       } else if (data.type === 'reaction') {
         publishReaction(data.reaction); // spec 11: pushed by the event ingestion; shown once by id
       } else if (data.type === 'error') {
         console.error('WebSocket error:', data.message);
         rasheedRef.current.setThinking(false);
         setIsProcessing(false);
       }
     };

     ws.onclose = () => {
       if (useWebSocket) {
         setConnectionStatus('error');
         console.log('WebSocket disconnected');
       }
     };

     ws.onerror = (error) => {
       if (useWebSocket) {
         setConnectionStatus('error');
         console.error('WebSocket error:', error);
       }
     };

     return () => {
       ws.close();
       clearTimeout(wsConnectTimer);
       if (restIntervalRef.current) {
         clearInterval(restIntervalRef.current);
       }
     };
   }, [conversationId, isAuthenticated, useWebSocket]);

   // REST API polling for messages (fallback mode)
   useEffect(() => {
     if (!useWebSocket && conversationId && connectionStatus === 'rest') {
       const fetchMessages = async () => {
         try {
           const response = await authFetch(`${API_BASE_URL}/rashid/conversations/${conversationId}/messages/`, {
             headers: {
             },
           });
           if (response.ok) {
             const data = await response.json();
             const newMessages = data.map((msg: any) => ({
               role: msg.role as 'user' | 'assistant',
               content: msg.content,
               timestamp: msg.created_at || new Date().toISOString(),
             }));
             setRestMessages(newMessages);
           }
         } catch (error) {
           console.error('Error fetching messages via REST:', error);
         }
       };

       fetchMessages();
       restIntervalRef.current = setInterval(fetchMessages, 2000);
     }

     return () => {
       if (restIntervalRef.current) {
         clearInterval(restIntervalRef.current);
       }
     };
   }, [useWebSocket, conversationId, connectionStatus]);

   const fetchConversations = async () => {
     try {
       const response = await authFetch(
         `${API_BASE_URL}/rashid/conversations/`,
         {
           headers: {
           },
         }
       );
       if (response.ok) {
         const data = await response.json();
         // Tolerate paginated ({results}), enveloped ({data}), or bare-array shapes;
         // never let a non-array reach the render (conversations.map would throw).
         const list = Array.isArray(data)
           ? data
           : Array.isArray(data?.results)
           ? data.results
           : Array.isArray(data?.data)
           ? data.data
           : [];
         setConversations(list);
       }
     } catch (error) {
       console.error('Error fetching conversations:', error);
     }
   };

   const startNewConversation = async (mode: string = 'general') => {
     try {
       const response = await authFetch(
         `${API_BASE_URL}/rashid/conversations/`,
         {
           method: 'POST',
           headers: {
             'Content-Type': 'application/json',
           },
           body: JSON.stringify({ mode }),
         }
       );

       if (response.ok) {
         const data = await response.json();
         setMessages([]);
         navigate(`/app/rashid/${data.id}`);
         fetchConversations();
       }
     } catch (error) {
       console.error('Error starting conversation:', error);
     }
   };

   const handleSendMessage = useCallback(() => {
     if (!inputMessage.trim()) return;

     const message = inputMessage.trim();
     setInputMessage('');

     if (useWebSocket && wsRef.current && connectionStatus === 'connected') {
       // Send via WebSocket
       setMessages((prev) => [
         ...prev,
         {
           role: 'user',
           content: message,
           timestamp: new Date().toISOString(),
         },
       ]);

       wsRef.current.send(
         JSON.stringify({
           type: 'message',
           message,
           language: lang,
         })
       );

       setIsProcessing(true);
     } else {
       // Send via REST API
       setRestMessages((prev) => [
         ...prev,
         {
           role: 'user',
           content: message,
           timestamp: new Date().toISOString(),
         },
       ]);
       setRestProcessing(true);

       authFetch(`${API_BASE_URL}/rashid/conversations/${conversationId}/send_message/`, {
         method: 'POST',
         headers: {
           'Content-Type': 'application/json',
         },
         body: JSON.stringify({ message, language: lang }),
       })
         .then((res) => res.json())
         .then((data) => {
           if (typeof data.emotion === 'string') rasheedRef.current.setEmotion(data.emotion as RasheedExpressionName);
           setRestMessages((prev) => [
             ...prev,
             {
               role: 'assistant',
               content: data.assistant_response,
               timestamp: new Date().toISOString(),
             },
           ]);
           setRestProcessing(false);
         })
         .catch((err) => {
           console.error('REST send error:', err);
           setRestProcessing(false);
         });
     }

     inputRef.current?.focus();
   }, [inputMessage, useWebSocket, wsRef.current, connectionStatus, conversationId, lang]);

  const handleKeyPress = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const deleteConversation = async (id: string) => {
    try {
      await authFetch(
        `${API_BASE_URL}/rashid/conversations/${id}/`,
        {
          method: 'DELETE',
          headers: {
          },
        }
      );
      fetchConversations();
      if (conversationId === id) {
        navigate('/app/rashid');
      }
    } catch (error) {
      console.error('Error deleting conversation:', error);
    }
  };

   const handleToolSelection = useCallback((toolName: string) => {
     setShowTools(false);

     if (useWebSocket && wsRef.current && connectionStatus === 'connected') {
       // Send via WebSocket
       wsRef.current.send(
         JSON.stringify({
           type: 'tool',
           tool: toolName,
           context: {}
         })
       );

       setMessages((prev) => [
         ...prev,
         {
           role: 'user',
           content: isAr ? `استخدام أداة: ${toolName}` : `Using tool: ${toolName}`,
           timestamp: new Date().toISOString(),
         },
       ]);

       setIsProcessing(true);
     } else {
       // Send via REST API
       setRestMessages((prev) => [
         ...prev,
         {
           role: 'user',
           content: isAr ? `استخدام أداة: ${toolName}` : `Using tool: ${toolName}`,
           timestamp: new Date().toISOString(),
         },
       ]);
       setRestProcessing(true);

       authFetch(`${API_BASE_URL}/rashid/conversations/${conversationId}/send_message/`, {
         method: 'POST',
         headers: {
           'Content-Type': 'application/json',
         },
         body: JSON.stringify({ message: `Use tool: ${toolName}` }),
       })
         .then((res) => res.json())
         .then((data) => {
           if (typeof data.emotion === 'string') rasheedRef.current.setEmotion(data.emotion as RasheedExpressionName);
           setRestMessages((prev) => [
             ...prev,
             {
               role: 'assistant',
               content: data.assistant_response,
               timestamp: new Date().toISOString(),
             },
           ]);
           setRestProcessing(false);
         })
         .catch((err) => {
           console.error('REST tool error:', err);
           setRestProcessing(false);
         });
     }
   }, [useWebSocket, wsRef.current, connectionStatus, conversationId, isAr]);

  if (!isAuthenticated) {
    return null;
  }

  return (
    <Layout>
      <div className="relative flex h-[calc(100vh-4rem)] bg-surface-2">
        {/* Sidebar */}
        <aside
          className={cn(
            'w-64 bg-card border-e flex flex-col transition-all duration-300',
            showSidebar
              ? 'translate-x-0 absolute inset-y-0 start-0 z-30 shadow-lg lg:static lg:shadow-none'
              : '-translate-x-full rtl:translate-x-full absolute'
          )}
          dir={dir}
        >
          {/* New Chat Button */}
          <div className="p-4 border-b">
            <Button
              onClick={() => startNewConversation(selectedMode)}
              className="w-full flex items-center justify-center gap-2"
            >
              <Plus className="h-4 w-4" />
              {isAr ? 'محادثة جديدة' : 'New Chat'}
            </Button>
          </div>

          {/* Mode Select */}
          <div className="px-4 pb-4 border-b">
            <div className="relative">
              <button
                onClick={() => setShowModeSelect(!showModeSelect)}
                className="w-full flex items-center justify-between px-3 py-2 text-sm border rounded-lg hover:bg-surface-1"
              >
                <span>
                  {MODES.find((m) => m.value === selectedMode)?.[isAr ? 'labelAr' : 'label']}
                </span>
                <ChevronDown className="h-4 w-4" />
              </button>
              {showModeSelect && (
                <div className="absolute top-full start-0 end-0 mt-1 bg-card border rounded-lg shadow-lg z-10">
                  {MODES.map((mode) => (
                    <button
                      key={mode.value}
                      onClick={() => {
                        setSelectedMode(mode.value);
                        setShowModeSelect(false);
                      }}
                      className={cn(
                        'w-full px-3 py-2 text-sm text-start hover:bg-surface-1',
                        selectedMode === mode.value && 'bg-primary-muted'
                      )}
                    >
                      {isAr ? mode.labelAr : mode.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <MemoryPanel />
          <RashidKnowsPanel />

          {/* Conversations List */}
          <div className="flex-1 overflow-y-auto p-2">
            {conversations.map((conv) => (
              <div
                key={conv.id}
                className={cn(
                  'group flex items-center justify-between p-2 rounded-lg cursor-pointer hover:bg-surface-1',
                  conversationId === conv.id && 'bg-primary-muted'
                )}
                onClick={() => navigate(`/app/rashid/${conv.id}`)}
              >
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium truncate">
                    {conv.title || MODES.find((m) => m.value === conv.mode)?.[isAr ? 'labelAr' : 'label']}
                  </p>
                  {conv.last_message && (
                    <p className="text-xs text-muted-foreground truncate">
                      {conv.last_message.preview}
                    </p>
                  )}
                </div>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    deleteConversation(conv.id);
                  }}
                  className="opacity-0 group-hover:opacity-100 p-1 hover:text-destructive"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        </aside>

        {/* Main Chat Area */}
        <main className="flex-1 min-w-0 flex flex-col" dir={dir}>
          {/* Header */}
          <header className="bg-card border-b px-4 py-3 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setShowSidebar(!showSidebar)}
                className="p-2 hover:bg-surface-1 rounded-lg lg:hidden"
                aria-label={isAr ? 'المحادثات' : 'Conversations'}
                aria-expanded={showSidebar}
              >
                <MessageSquare className="h-5 w-5" aria-hidden="true" />
              </button>
              <div>
                <h1 className="text-lg font-semibold flex items-center gap-2">
                  {isAr ? 'رشيد - مستشارك المهني' : 'Rasheed - Your Career Mentor'}
                  <BetaBadge feature="rashid" />
                </h1>
                <p className="text-sm text-muted-foreground flex items-center gap-1">
                  {isConnected ? (
                    <>
                      <Wifi className="h-3 w-3 text-success" />
                      {isAr ? 'متصل' : 'Connected'}
                    </>
                  ) : (
                    <>
                      <WifiOff className="h-3 w-3 text-destructive" />
                      {isAr ? 'غير متصل' : 'Disconnected'}
                    </>
                  )}
                </p>
              </div>
            </div>
            <Button
              onClick={() => setShowTools(!showTools)}
              variant={showTools ? 'default' : 'outline'}
              className="flex items-center gap-2"
            >
              <Wrench className="h-4 w-4" />
              {isAr ? 'الأدوات' : 'Tools'}
            </Button>
          </header>

          {/* Tools Panel */}
          {showTools && (
            <ToolSelector
              onSelectTool={handleToolSelection}
              onClose={() => setShowTools(false)}
              isAr={isAr}
            />
          )}

          {/* Messages */}
          <div className="relative flex-1 overflow-y-auto p-4 space-y-4" style={{ background: "radial-gradient(120% 80% at 50% -10%, hsl(var(--primary) / 0.05), transparent 60%)" }}>
            {messages.length === 0 && (
              <div className="flex flex-col items-center justify-center h-full text-center">
                <RasheedAvatar expression="greeting" size={104} />
                <p className="mt-5 text-xl font-semibold text-foreground">
                  {isAr ? 'ابدأ محادثة مع رشيد' : 'Start a conversation with Rasheed'}
                </p>
                <p className="mt-1 text-sm text-muted-foreground max-w-sm">
                  {isAr
                    ? 'اسأل عن أي سؤال مهني - سيرتك الذاتية، المقابلات، أو المسار المهني'
                    : 'Ask about anything career-related — your CV, interviews, or career path'}
                </p>
                {/* Quick-start prompts */}
                <div className="mt-6 flex flex-wrap justify-center gap-2 max-w-md">
                  {(isAr
                    ? ['راجع سيرتي الذاتية', 'جهّزني لمقابلة', 'اقترح مسار مهني', 'اكتب خطاب تقديم']
                    : ['Review my CV', 'Prep me for an interview', 'Suggest a career path', 'Write a cover letter']
                  ).map((s) => (
                    <button
                      key={s}
                      onClick={() => { setInputMessage(s); setTimeout(handleSendMessage, 0); }}
                      disabled={!isConnected}
                      className="rounded-full border border-primary/20 bg-primary/5 px-3.5 py-1.5 text-sm font-medium text-primary hover:bg-primary/10 disabled:opacity-50 transition-colors"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={cn('flex', msg.role === 'user' ? 'justify-end' : 'justify-start')}
              >
                <div
                  className={cn(
                    'max-w-[80%] px-4 py-3 rounded-2xl',
                    msg.role === 'user'
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-card border'
                  )}
                >
                  <p className="whitespace-pre-wrap text-sm leading-relaxed">{msg.content}</p>
                </div>
              </div>
            ))}

            {isProcessing && (
              <div className="flex justify-start">
                <div className="bg-card border px-4 py-3 rounded-2xl">
                  <div className="flex items-center gap-2 text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span className="text-sm">{isAr ? 'جاري التفكير...' : 'Thinking...'}</span>
                  </div>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Input */}
          <div className="bg-card border-t p-4">
            <div className="max-w-4xl mx-auto flex gap-3">
              <input
                ref={inputRef}
                type="text"
                value={inputMessage}
                onChange={(e) => setInputMessage(e.target.value)}
                onKeyPress={handleKeyPress}
                placeholder={isAr ? 'اكتب رسالتك...' : 'Type your message...'}
                aria-label={isAr ? 'رسالتك لرشيد' : 'Your message to Rashid'}
                className="flex-1 px-4 py-3 bg-surface-1 border rounded-xl focus:outline-none focus:ring-2 focus:ring-primary/50"
                disabled={!isConnected || isProcessing}
                dir={dir}
              />
              <Button
                onClick={handleSendMessage}
                disabled={!isConnected || !inputMessage.trim() || isProcessing}
                size="icon"
                className="h-12 w-12 rounded-xl"
                aria-label={isAr ? 'إرسال الرسالة' : 'Send message'}
              >
                <Send className="h-5 w-5 rtl:-scale-x-100" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </main>
      </div>
    </Layout>
  );
}
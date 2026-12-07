/**
 * Interview Practice Page
 * AI-powered mock interview practice with scoring and feedback
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { track } from '@/lib/track';
import {
  Mic,
  MicOff,
  CheckCircle,
  XCircle,
  ChevronRight,
  ChevronLeft,
  Loader2,
  BarChart3,
  Award,
  Target,
  MessageSquare,
  ArrowRight,
  Volume2
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import { useAuth } from '@/hooks/use-auth';
import { useTheme } from '@/hooks/use-theme';
import { useToast } from '@/hooks/use-toast';
import { cn } from '@/lib/utils';
import { AppShell } from '@/components/shells/AppShell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { 
  Radar, 
  RadarChart, 
  PolarGrid, 
  PolarAngleAxis, 
  PolarRadiusAxis, 
  ResponsiveContainer,
  Tooltip
} from 'recharts';
import { apiRequest, apiRequestBlob, ApiError } from '@/services/client';
import { MAX_RECORDING_SECONDS, recordingLimitNote, recordingLimitReached, type RecordingLimit } from '@/lib/recordingLimits';

type InterviewType = 'technical' | 'behavioral' | 'coding' | 'system_design' | 'case_study';
type Difficulty = 'easy' | 'medium' | 'hard';

interface Question {
  id: number;
  index: number;
  question: string;
  answer?: string;
  score?: number;
  feedback?: string;
  dimensions?: Record<string, number>;
}

interface InterviewSession {
  id: string;
  interview_type: InterviewType;
  target_role: string;
  difficulty: Difficulty;
  questions: Question[];
  overall_score?: number;
  score_breakdown?: {
    dimensions: Record<string, number>;
    total_questions: number;
    average_score: number;
  };
  feedback_summary?: string;
}

const INTERVIEW_TYPES = [
  { value: 'technical', label: 'Technical', labelAr: 'تقني', icon: CodeIcon },
  { value: 'behavioral', label: 'Behavioral', labelAr: 'سلوكي', icon: UsersIcon },
  { value: 'coding', label: 'Coding', labelAr: 'برمجة', icon: CodeIcon },
  { value: 'system_design', label: 'System Design', labelAr: 'تصميم النظام', icon: LayoutIcon },
  { value: 'case_study', label: 'Case Study', labelAr: 'دراسة حالة', icon: BookIcon },
];

const DIFFICULTIES = [
  { value: 'easy', label: 'Easy', labelAr: 'سهل' },
  { value: 'medium', label: 'Medium', labelAr: 'متوسط' },
  { value: 'hard', label: 'Hard', labelAr: 'صعب' },
];

// Icons
function CodeIcon({ className }: { className?: string }) {
  return <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" /></svg>;
}
function UsersIcon({ className }: { className?: string }) {
  return <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" /></svg>;
}
function LayoutIcon({ className }: { className?: string }) {
  return <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 5a1 1 0 011-1h14a1 1 0 011 1v2a1 1 0 01-1 1H5a1 1 0 01-1-1V5zM4 13a1 1 0 011-1h6a1 1 0 011 1v6a1 1 0 01-1 1H5a1 1 0 01-1-1v-6zM16 13a1 1 0 011-1h2a1 1 0 011 1v6a1 1 0 01-1 1h-2a1 1 0 01-1-1v-6z" /></svg>;
}
function BookIcon({ className }: { className?: string }) {
  return <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253" /></svg>;
}

export default function InterviewPractice() {
  const { isAuthenticated } = useAuth();
  const { lang } = useTheme();
  const isAr = lang === 'ar';
  const { toast } = useToast();
  const textModeNote = isAr
    ? 'الصوت غير متاح الآن، لذا تعمل هذه المقابلة بالنص. اكتب إجاباتك.'
    : 'Voice is not available right now, so this interview runs in text mode. Type your answers.';
  const navigate = useNavigate();

  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [answer, setAnswer] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [targetRole, setTargetRole] = useState('');
  const [selectedType, setSelectedType] = useState<InterviewType>('technical');
  const [selectedDifficulty, setSelectedDifficulty] = useState<Difficulty>('medium');
  const [mode, setMode] = useState<'text' | 'voice'>('text');

  // Voice mode state
  const [isRecording, setIsRecording] = useState(false);
  const [voiceTranscript, setVoiceTranscript] = useState('');
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const audioPlayerRef = useRef<HTMLAudioElement | null>(null);
  const recognitionRef = useRef<any>(null);
  const liveTranscriptRef = useRef('');
  const recordStartRef = useRef(0);
  const recordBytesRef = useRef(0);
  const recordTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Redirect if not authenticated
  useEffect(() => {
    if (!isAuthenticated) {
      navigate('/login', { state: { from: '/app/interviews' } });
    }
  }, [isAuthenticated, navigate]);

  // Start new interview
  const startInterview = async () => {
    if (!targetRole.trim()) return;
    
    setIsProcessing(true);
    try {
      const data = await apiRequest<any>(`/interviews/start/`, {
        method: 'POST',
        body: {
          interview_type: selectedType,
          target_role: targetRole,
          difficulty: selectedDifficulty,
          mode,
          language: isAr ? 'ar' : 'en',
        },
      });
      setSession({
        id: data.session_id,
        interview_type: data.interview_type,
        target_role: data.target_role,
        difficulty: data.difficulty,
        questions: data.current_question ? [{
          id: data.current_question.id,
          index: data.current_question.index,
          question: data.current_question.question,
        }] : [],
      });
      setStep(2);
      setCurrentQuestionIndex(0);
      track('interview_started', { mode: data.mode ?? mode });
      // Voice is off or has no provider: the server started a text session. Say so and switch.
      if (mode === 'voice' && data.mode === 'text') {
        setMode('text');
        toast({ title: isAr ? 'وضع النص' : 'Text mode', description: data.voice_note?.[isAr ? 'ar' : 'en'] ?? textModeNote });
        return;
      }
      // Read first question aloud in voice mode
      if (mode === 'voice' && data.current_question?.question && 'speechSynthesis' in window) {
        const utter = new SpeechSynthesisUtterance(data.current_question.question);
        utter.lang = isAr ? 'ar-SA' : 'en-US';
        window.speechSynthesis.speak(utter);
      }
    } catch (error) {
      const isConn = !(error instanceof ApiError);
      toast({
        title: isConn
          ? (isAr ? 'خطأ في الاتصال' : 'Connection error')
          : (isAr ? 'فشل بدء المقابلة' : 'Failed to start interview'),
        description: isConn
          ? (isAr ? 'تحقق من الإنترنت.' : 'Check your internet.')
          : (isAr ? 'حاول مرة أخرى.' : 'Please try again.'),
        variant: 'destructive',
      });
      console.error('Error starting interview:', error);
    } finally {
      setIsProcessing(false);
    }
  };

  // Submit answer
  const submitAnswer = async () => {
    if (!answer.trim() || !session) return;
    
    setIsProcessing(true);
    try {
      const data = await apiRequest<any>(`/interviews/${session.id}/answer/`, {
        method: 'POST',
        body: { answer },
      });

      // Update current question with score
      const updatedQuestions = [...session.questions];
      updatedQuestions[currentQuestionIndex] = {
        ...updatedQuestions[currentQuestionIndex],
        answer,
        score: data.score,
        feedback: data.feedback,
        dimensions: data.dimensions,
      };

      setSession({
        ...session,
        questions: updatedQuestions,
      });

      if (data.next_question) {
        // Add next question
        const nextQuestion = {
          id: data.next_question.id,
          index: data.next_question.index,
          question: data.next_question.question,
        };
        setSession({
          ...session,
          questions: [...updatedQuestions, nextQuestion],
        });
        setCurrentQuestionIndex(currentQuestionIndex + 1);
        setAnswer('');
      } else {
        // All questions answered, go to results
        await completeInterview();
      }
    } catch (error) {
      toast({ title: isAr ? 'تعذر إرسال الإجابة' : 'Couldn\'t submit answer', description: isAr ? 'حاول مرة أخرى.' : 'Please try again.', variant: 'destructive' });
      console.error('Error submitting answer:', error);
    } finally {
      setIsProcessing(false);
    }
  };

  // Complete interview
  const completeInterview = async () => {
    if (!session) return;
    
    setIsProcessing(true);
    try {
      const data = await apiRequest<any>(`/interviews/${session.id}/complete/`, {
        method: 'POST',
      });
      setSession({
        ...session,
        overall_score: data.overall_score,
        score_breakdown: data.score_breakdown,
        feedback_summary: data.feedback_summary,
      });
      setStep(3);
    } catch (error) {
      toast({ title: isAr ? 'تعذر إنهاء المقابلة' : 'Couldn\'t finish interview', description: isAr ? 'حاول مرة أخرى.' : 'Please try again.', variant: 'destructive' });
      console.error('Error completing interview:', error);
    } finally {
      setIsProcessing(false);
    }
  };

  // Voice recording controls — uses browser SpeechRecognition (Arabic + English)
  // with fallback to MediaRecorder + backend transcription
  const hasSpeechRecognition = typeof window !== 'undefined' &&
    (('SpeechRecognition' in window) || ('webkitSpeechRecognition' in window));

  // Recordings stop at 10 MB or 5 minutes (server and proxy limits) and tell the user why.
  const stopAtLimit = (limit: Exclude<RecordingLimit, null>) => {
    toast({ title: isAr ? 'انتهى التسجيل' : 'Recording stopped', description: recordingLimitNote(limit, isAr) });
    stopRecording();
  };

  const armRecordingTimer = () => {
    recordStartRef.current = Date.now();
    recordBytesRef.current = 0;
    if (recordTimerRef.current) clearTimeout(recordTimerRef.current);
    recordTimerRef.current = setTimeout(() => stopAtLimit('time'), MAX_RECORDING_SECONDS * 1000);
  };

  const startRecording = async () => {
    setVoiceTranscript('');
    liveTranscriptRef.current = '';
    armRecordingTimer();

    if (hasSpeechRecognition) {
      const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      const recognition = new SR();
      recognition.lang = isAr ? 'ar-SA' : 'en-US';
      recognition.continuous = true;
      recognition.interimResults = true;

      recognition.onresult = (event: any) => {
        let final = '';
        let interim = '';
        for (let i = 0; i < event.results.length; i++) {
          const t = event.results[i][0].transcript;
          if (event.results[i].isFinal) final += t + ' ';
          else interim = t;
        }
        liveTranscriptRef.current = (final + interim).trim();
        setVoiceTranscript(liveTranscriptRef.current);
      };

      recognition.onerror = (event: any) => {
        console.error('Speech recognition error:', event.error);
        if (event.error === 'not-allowed') {
          toast({ title: isAr ? 'الميكروفون' : 'Microphone', description: isAr ? 'يرجى السماح بالوصول إلى الميكروفون' : 'Please allow microphone access', variant: 'destructive' });
        }
        setIsRecording(false);
      };

      recognition.onend = () => {
        // If still marked as recording, user didn't stop manually — auto-submit
      };

      recognitionRef.current = recognition;
      recognition.start();
      setIsRecording(true);
    } else {
      // Fallback: MediaRecorder + backend transcription
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const mediaRecorder = new MediaRecorder(stream);
        mediaRecorderRef.current = mediaRecorder;
        audioChunksRef.current = [];

        mediaRecorder.ondataavailable = (event) => {
          if (event.data.size > 0) {
            audioChunksRef.current.push(event.data);
            recordBytesRef.current += event.data.size;
            const limit = recordingLimitReached(recordBytesRef.current, (Date.now() - recordStartRef.current) / 1000);
            if (limit && mediaRecorder.state === 'recording') stopAtLimit(limit);
          }
        };

        mediaRecorder.onstop = () => {
          const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' });
          stream.getTracks().forEach(track => track.stop());
          submitVoiceAnswer(audioBlob, (Date.now() - recordStartRef.current) / 1000);
        };

        mediaRecorder.start(1000);  // a chunk every second, so the size limit is checked while recording
        setIsRecording(true);
      } catch (error) {
        toast({ title: isAr ? 'الميكروفون' : 'Microphone', description: isAr ? 'لا يمكن الوصول إلى الميكروفون' : 'Cannot access microphone', variant: 'destructive' });
      }
    }
  };

  const stopRecording = () => {
    setIsRecording(false);
    if (recordTimerRef.current) {
      clearTimeout(recordTimerRef.current);
      recordTimerRef.current = null;
    }

    if (recognitionRef.current) {
      recognitionRef.current.stop();
      recognitionRef.current = null;
      const transcript = liveTranscriptRef.current.trim();
      if (transcript) {
        // Submit the browser-transcribed text as a regular text answer
        setAnswer(transcript);
        setVoiceTranscript(transcript);
        submitTextAnswer(transcript);
      }
      return;
    }

    if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
      mediaRecorderRef.current.stop();
    }
  };

  const submitTextAnswer = async (text: string) => {
    if (!text.trim() || !session) return;
    setIsProcessing(true);
    try {
      const data = await apiRequest<any>(`/interviews/${session.id}/answer/`, {
        method: 'POST',
        body: { answer: text },
      });
      const updatedQuestions = [...session.questions];
      updatedQuestions[currentQuestionIndex] = {
        ...updatedQuestions[currentQuestionIndex],
        answer: text,
        score: data.score,
        feedback: data.feedback,
        dimensions: data.dimensions,
      };
      setSession({ ...session, questions: updatedQuestions });
      if (data.next_question) {
        setSession({
          ...session,
          questions: [...updatedQuestions, {
            id: data.next_question.id,
            index: data.next_question.index,
            question: data.next_question.question,
          }],
        });
        setCurrentQuestionIndex(currentQuestionIndex + 1);
        setVoiceTranscript('');
        // Read next question aloud using browser TTS
        if ('speechSynthesis' in window) {
          const utter = new SpeechSynthesisUtterance(data.next_question.question);
          utter.lang = isAr ? 'ar-SA' : 'en-US';
          window.speechSynthesis.speak(utter);
        }
      } else {
        await completeInterview();
      }
    } catch (error) {
      toast({ title: isAr ? 'تعذر إرسال الإجابة' : 'Couldn\'t submit answer', description: isAr ? 'حاول مرة أخرى.' : 'Please try again.', variant: 'destructive' });
      console.error('Error submitting voice text answer:', error);
    } finally {
      setIsProcessing(false);
    }
  };

  const submitVoiceAnswer = async (audioBlob: Blob, seconds?: number) => {
    if (!session) return;

    setIsProcessing(true);
    try {
      const formData = new FormData();
      formData.append('audio', audioBlob, 'recording.webm');
      formData.append('language', isAr ? 'ar' : 'en');
      if (seconds !== undefined) formData.append('duration_seconds', String(Math.round(seconds)));

      const data = await apiRequest<any>(`/interviews/${session.id}/voice-answer/`, {
        method: 'POST',
        formData,
      });

      {
        // Show transcript
        setVoiceTranscript(data.transcript || '');

        // Update current question with score
        const updatedQuestions = [...session.questions];
        updatedQuestions[currentQuestionIndex] = {
          ...updatedQuestions[currentQuestionIndex],
          answer: data.transcript,
          score: data.score,
          feedback: data.feedback,
          dimensions: data.dimensions,
        };

        setSession({
          ...session,
          questions: updatedQuestions,
        });

        // Play next question audio
        if (data.next_question_audio) {
          playBase64Audio(data.next_question_audio);
        }

        if (data.next_question) {
          // Add next question
          const nextQuestion = {
            id: data.next_question.id,
            index: data.next_question.index,
            question: data.next_question.question,
          };
          setSession({
            ...session,
            questions: [...updatedQuestions, nextQuestion],
          });
          setCurrentQuestionIndex(currentQuestionIndex + 1);
          setVoiceTranscript('');
        } else {
          // All questions answered, go to results
          await completeInterview();
        }
      }
    } catch (error) {
      const textMode = error instanceof ApiError && (error.data as { errors?: { text_mode?: boolean } } | undefined)?.errors?.text_mode;
      if (textMode) {
        setMode('text');
        toast({ title: isAr ? 'وضع النص' : 'Text mode', description: textModeNote });
        return;
      }
      toast({ title: isAr ? 'تعذر إرسال التسجيل' : 'Couldn\'t submit recording', description: isAr ? 'حاول مرة أخرى.' : 'Please try again.', variant: 'destructive' });
      console.error('Error submitting voice answer:', error);
    } finally {
      setIsProcessing(false);
    }
  };

  const playBase64Audio = (base64Audio: string) => {
    const binaryString = atob(base64Audio);
    const bytes = new Uint8Array(binaryString.length);
    for (let i = 0; i < binaryString.length; i++) {
      bytes[i] = binaryString.charCodeAt(i);
    }
    const blob = new Blob([bytes], { type: 'audio/mpeg' });
    const url = URL.createObjectURL(blob);

    if (audioPlayerRef.current) {
      audioPlayerRef.current.pause();
    }
    const audio = new Audio(url);
    audioPlayerRef.current = audio;
    audio.play();
    audio.onended = () => URL.revokeObjectURL(url);
  };

  // Render step 1: Configuration
  const renderStep1 = () => (
    <div className="max-w-2xl mx-auto space-y-8">
      <div className="text-center space-y-2">
        <h2 className="text-3xl font-bold">
          {isAr ? 'ابدأ مقابلة تدريبية' : 'Start a Mock Interview'}
        </h2>
        <p className="text-muted-foreground">
          {isAr 
            ? 'اختر نوع المقابلة والوظيفة المستهدفة لبدء التدريب'
            : 'Select interview type and target role to begin practice'}
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>
            {isAr ? 'إعدادات المقابلة' : 'Interview Settings'}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-6">
          {/* Target Role */}
          <div className="space-y-2">
            <Label htmlFor="targetRole">
              {isAr ? 'الوظيفة المستهدفة' : 'Target Role'}
            </Label>
            <Input
              id="targetRole"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              placeholder={isAr ? 'مثال: مهندس برمجيات' : 'e.g., Software Engineer'}
              
            />
          </div>

          {/* Interview Type */}
          <div className="space-y-2">
            <Label>{isAr ? 'نوع المقابلة' : 'Interview Type'}</Label>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
              {INTERVIEW_TYPES.map((type) => (
                <button
                  key={type.value}
                  onClick={() => setSelectedType(type.value as InterviewType)}
                  className={cn(
                    'flex flex-col items-center justify-center p-4 rounded-lg border-2 transition-all',
                    selectedType === type.value
                      ? 'border-primary bg-primary/10'
                      : 'border-border hover:border-primary/40'
                  )}
                >
                  <type.icon className="w-8 h-8 mb-2 text-primary" />
                  <span className="text-sm font-medium">{isAr ? type.labelAr : type.label}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Difficulty */}
          <div className="space-y-2">
            <Label>{isAr ? 'مستوى الصعوبة' : 'Difficulty Level'}</Label>
            <div className="flex gap-3">
              {DIFFICULTIES.map((diff) => (
                <button
                  key={diff.value}
                  onClick={() => setSelectedDifficulty(diff.value as Difficulty)}
                  className={cn(
                    'flex-1 py-2 px-4 rounded-lg border transition-all',
                    selectedDifficulty === diff.value
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border hover:bg-accent'
                  )}
                >
                  {isAr ? diff.labelAr : diff.label}
                </button>
              ))}
            </div>
          </div>

          {/* Mode Selector */}
          <div className="space-y-2">
            <Label>{isAr ? 'وضع المقابلة' : 'Interview Mode'}</Label>
            <div className="flex gap-3">
              <button
                onClick={() => setMode('text')}
                className={cn(
                  'flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-lg border transition-all',
                  mode === 'text'
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border hover:bg-accent'
                )}
              >
                <MessageSquare className="w-4 h-4" />
                {isAr ? 'نصي' : 'Text'}
              </button>
              <button
                onClick={() => setMode('voice')}
                className={cn(
                  'flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-lg border transition-all',
                  mode === 'voice'
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border hover:bg-accent'
                )}
              >
                <Mic className="w-4 h-4" />
                {isAr ? 'صوتي' : 'Voice'}
              </button>
            </div>
          </div>

          <Button
            onClick={startInterview}
            disabled={!targetRole.trim() || isProcessing}
            className="w-full"
            size="lg"
          >
            {isProcessing ? (
              <>
                <Loader2 className="w-5 h-5 animate-spin me-2" />
                {isAr ? 'جاري البدء...' : 'Starting...'}
              </>
            ) : (
              <>
                {isAr ? 'ابدأ المقابلة' : 'Start Interview'}
                <ChevronRight className="rtl:rotate-180 w-5 h-5 me-2" />
              </>
            )}
          </Button>
        </CardContent>
      </Card>
    </div>
  );

  // Render step 2: Q&A Flow
  const renderStep2 = () => {
    const currentQuestion = session?.questions[currentQuestionIndex];
    const totalQuestions = session?.questions.length || 0;

    return (
      <div className="max-w-3xl mx-auto space-y-6">
        {/* Progress Header */}
        <div className="flex items-center justify-between">
          <Button variant="ghost" onClick={() => setStep(1)}>
            {isAr ? 'عودة' : 'Back'}
          </Button>
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted-foreground">
              {isAr ? 'سؤال' : 'Question'} {currentQuestionIndex + 1} / {totalQuestions}
            </span>
            <div className="w-32 h-2 bg-muted rounded-full overflow-hidden">
              <div 
                className="h-full bg-primary transition-all duration-300"
                style={{ width: `${((currentQuestionIndex + 1) / totalQuestions) * 100}%` }}
              />
            </div>
          </div>
        </div>

        {/* Question Card */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <MessageSquare className="w-5 h-5 text-primary" />
              {isAr ? 'السؤال' : 'Question'}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-lg font-medium leading-relaxed">
              {currentQuestion?.question}
            </p>
          </CardContent>
        </Card>

        {/* Answer Area */}
        <Card>
          <CardHeader>
            <CardTitle>
              {isAr ? 'إجابتك' : 'Your Answer'}
            </CardTitle>
            <CardDescription>
              {mode === 'voice'
                ? (isAr
                  ? 'اضغط على الميكروفون للتسجيل ثم اضغط مرة أخرى لإيقافه'
                  : 'Press the microphone to record, then press again to stop')
                : (isAr
                  ? 'اكتب إجابتك بتفصيل كافٍ لتقييمها بدقة'
                  : 'Write your answer with enough detail for accurate evaluation')}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {mode === 'voice' ? (
              <div className="flex flex-col items-center space-y-4">
                {/* Microphone Button */}
                <button
                  onClick={isRecording ? stopRecording : startRecording}
                  disabled={isProcessing}
                  aria-label={isRecording ? (isAr ? 'إيقاف التسجيل' : 'Stop recording') : (isAr ? 'بدء التسجيل' : 'Start recording')}
                  className={cn(
                    'w-24 h-24 rounded-full flex items-center justify-center transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
                    isRecording
                      ? 'bg-destructive hover:bg-destructive/90 animate-pulse'
                      : 'bg-primary hover:bg-primary/90',
                    isProcessing && 'opacity-50 cursor-not-allowed'
                  )}
                >
                  {isProcessing ? (
                    <Loader2 className="w-10 h-10 text-primary-foreground animate-spin" />
                  ) : isRecording ? (
                    <MicOff className="w-10 h-10 text-primary-foreground" />
                  ) : (
                    <Mic className="w-10 h-10 text-primary-foreground" />
                  )}
                </button>
                <p className="text-sm text-muted-foreground">
                  {isProcessing
                    ? (isAr ? 'جاري المعالجة...' : 'Processing...')
                    : isRecording
                    ? (isAr ? 'جاري التسجيل... اضغط لإيقاف' : 'Recording... Click to stop')
                    : (isAr ? 'اضغط للتسجيل' : 'Click to record')}
                </p>

                {/* Transcript Display */}
                {voiceTranscript && (
                  <div className="w-full p-4 bg-background dark:bg-card rounded-lg">
                    <p className="text-sm font-medium text-muted-foreground mb-1">
                      {isAr ? 'النص المستخرج:' : 'Transcript:'}
                    </p>
                    <p className="text-foreground">{voiceTranscript}</p>
                  </div>
                )}

                {/* Play Question Audio Button */}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    if (session && currentQuestion) {
                      apiRequestBlob(
                        `/interviews/${session.id}/question-audio/${currentQuestion.index}/`,
                        { params: { language: isAr ? 'ar' : 'en' } }
                      )
                        .then(({ blob }) => {
                          if (blob.type.includes('json')) {  // no audio provider: the server sent the text
                            toast({ title: isAr ? 'الصوت غير متاح' : 'Audio not available', description: textModeNote });
                            return;
                          }
                          const url = URL.createObjectURL(blob);
                          const audio = new Audio(url);
                          audioPlayerRef.current = audio;
                          audio.play();
                          audio.onended = () => URL.revokeObjectURL(url);
                        })
                        .catch(err => console.error('Error playing question audio:', err));
                    }
                  }}
                >
                  <Volume2 className="w-4 h-4 me-2" />
                  {isAr ? 'استمع للسؤال' : 'Listen to Question'}
                </Button>
              </div>
            ) : (
              <>
                <Textarea
                  value={answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  placeholder={isAr
                    ? 'اكتب إجابتك هنا...'
                    : 'Type your answer here...'}
                  className={cn(
                    'min-h-[200px] resize-y',
                    'text-start'
                  )}
                />
                <div className="mt-4 flex justify-end">
                  <Button
                    onClick={submitAnswer}
                    disabled={!answer.trim() || isProcessing}
                    size="lg"
                  >
                    {isProcessing ? (
                      <>
                        <Loader2 className="w-5 h-5 animate-spin me-2" />
                        {isAr ? 'جاري التقييم...' : 'Evaluating...'}
                      </>
                    ) : (
                      <>
                        {isAr ? 'إرسال الإجابة' : 'Submit Answer'}
                        <ChevronRight className="rtl:rotate-180 w-5 h-5 me-2" />
                      </>
                    )}
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        {/* Previous Answer (if any) */}
        {currentQuestionIndex > 0 && (
          <Card className="border-success/30">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-success">
                <CheckCircle className="w-5 h-5" />
                {isAr ? 'السؤال السابق' : 'Previous Question'}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="font-medium mb-2">
                {session?.questions[currentQuestionIndex - 1]?.question}
              </p>
              <div className="bg-success/10 p-3 rounded-lg">
                <p className="text-sm text-success">
                  {isAr ? 'الإجابة:' : 'Answer:'} 
                  {session?.questions[currentQuestionIndex - 1]?.answer}
                </p>
                <p className="text-sm text-success mt-1">
                  {isAr ? 'النتيجة:' : 'Score:'} 
                  {session?.questions[currentQuestionIndex - 1]?.score}/10
                </p>
              </div>
            </CardContent>
          </Card>
        )}
      </div>
    );
  };

  // Render step 3: Results
  const renderStep3 = () => {
    if (!session?.score_breakdown) return null;

    const dimensions = session.score_breakdown.dimensions;
    const chartData = dimensions ? Object.entries(dimensions).map(([name, value]) => ({
      subject: name,
      A: value,
      fullMark: 10,
    })) : [];

    return (
      <div className="max-w-4xl mx-auto space-y-8">
        {/* Results Header */}
        <div className="text-center space-y-4">
          <div className="inline-flex items-center justify-center w-24 h-24 rounded-full bg-primary/10">
            <Award className="w-12 h-12 text-primary" />
          </div>
          <h2 className="text-4xl font-bold">
            {isAr ? 'نتيجة المقابلة' : 'Interview Results'}
          </h2>
          <p className="text-xl text-muted-foreground">
            {isAr ? 'ممتاز! لقد أتممت المقابلة' : 'Great job! You completed the interview'}
          </p>
        </div>

        {/* Overall Score */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <Card className="text-center">
            <CardHeader>
              <CardDescription>
                {isAr ? 'النتيجة الإجمالية' : 'Overall Score'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="text-5xl font-bold text-primary">
                {session.overall_score}/10
              </div>
              <div className="mt-2">
                {session.overall_score! >= 8 ? (
                  <span className="text-success font-medium">
                    {isAr ? 'ممتاز' : 'Excellent'}
                  </span>
                ) : session.overall_score! >= 6 ? (
                  <span className="text-primary font-medium">
                    {isAr ? 'جيد جداً' : 'Very Good'}
                  </span>
                ) : (
                  <span className="text-warning-foreground font-medium">
                    {isAr ? 'جيد' : 'Good'}
                  </span>
                )}
              </div>
            </CardContent>
          </Card>

          <Card className="text-center">
            <CardHeader>
              <CardDescription>
                {isAr ? 'عدد الأسئلة' : 'Questions'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="text-5xl font-bold text-foreground">
                {session.score_breakdown.total_questions}
              </div>
              <div className="mt-2 text-muted-foreground">
                {isAr ? 'تمت الإجابة' : 'Answered'}
              </div>
            </CardContent>
          </Card>

          <Card className="text-center">
            <CardHeader>
              <CardDescription>
                {isAr ? 'المجال' : 'Field'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold text-foreground">
                {session.target_role}
              </div>
              <div className="mt-2 text-muted-foreground capitalize">
                {isAr 
                  ? INTERVIEW_TYPES.find(t => t.value === session.interview_type)?.labelAr 
                  : INTERVIEW_TYPES.find(t => t.value === session.interview_type)?.label}
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Radar Chart */}
        {chartData.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <BarChart3 className="w-5 h-5 text-primary" />
                {isAr ? 'تحليل الأداء' : 'Performance Analysis'}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="h-[400px]">
                <ResponsiveContainer width="100%" height="100%">
                  <RadarChart cx="50%" cy="50%" outerRadius="80%" data={chartData}>
                    <PolarGrid />
                    <PolarAngleAxis 
                      dataKey="subject" 
                      tick={{ fill: 'hsl(var(--muted-foreground))', fontSize: 12 }}
                    />
                    <PolarRadiusAxis angle={30} domain={[0, 10]} />
                    <Radar
                      name="Score"
                      dataKey="A"
                      stroke="hsl(var(--primary))"
                      fill="hsl(var(--primary))"
                      fillOpacity={0.6}
                    />
                    <Tooltip 
                      contentStyle={{ 
                        backgroundColor: 'hsl(var(--card))',
                        borderRadius: '8px',
                        border: '1px solid hsl(var(--border))'
                      }}
                    />
                  </RadarChart>
                </ResponsiveContainer>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Feedback Summary */}
        {session.feedback_summary && (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <MessageSquare className="w-5 h-5 text-primary" />
                {isAr ? 'ملخص التغذية الراجعة' : 'Feedback Summary'}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-lg leading-relaxed">
                {session.feedback_summary}
              </p>
            </CardContent>
          </Card>
        )}

        {/* Action Buttons */}
        <div className="flex gap-4 justify-center">
          <Button onClick={() => setStep(1)} variant="outline" size="lg">
            {isAr ? 'مقابلة جديدة' : 'New Interview'}
          </Button>
          <Button onClick={() => navigate('/app/profile')} size="lg">
            {isAr ? 'عرض الملف الشخصي' : 'View Profile'}
          </Button>
        </div>
      </div>
    );
  };

  if (!isAuthenticated) return null;

  return (
    <AppShell>
      <div className="container mx-auto px-4 py-8">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
        >
          <div className="mb-8">
            <h1 className="font-display text-4xl font-semibold">
              {isAr ? 'تدريب المقابلات' : 'Interview Practice'}
            </h1>
            <p className="text-muted-foreground mt-2">
              {isAr 
                ? 'مارس مهاراتك مع الذكاء الاصطناعي' 
                : 'Practice your skills with AI'}
            </p>
          </div>

          <AnimatePresence mode="wait">
            {step === 1 && (
              <motion.div
                key="step1"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
              >
                {renderStep1()}
              </motion.div>
            )}
            {step === 2 && (
              <motion.div
                key="step2"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
              >
                {renderStep2()}
              </motion.div>
            )}
            {step === 3 && (
              <motion.div
                key="step3"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
              >
                {renderStep3()}
              </motion.div>
            )}
          </AnimatePresence>
        </motion.div>
      </div>
    </AppShell>
  );
}
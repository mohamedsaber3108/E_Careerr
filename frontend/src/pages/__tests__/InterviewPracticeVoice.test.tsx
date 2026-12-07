/** Voice interviews fall back to text mode with an EN/AR note when voice is off or has no provider. */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  toast: vi.fn(),
  lang: 'en' as 'en' | 'ar',
}));

vi.mock('@/services/client', async (orig) => ({ ...(await orig<object>()), apiRequest: mocks.apiRequest }));
vi.mock('@/hooks/use-auth', () => ({ useAuth: () => ({ isAuthenticated: true, user: { id: 1 } }) }));
vi.mock('@/hooks/use-theme', () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === 'ar' ? 'rtl' : 'ltr' }) }));
vi.mock('@/hooks/use-toast', () => ({ useToast: () => ({ toast: mocks.toast }) }));
vi.mock('@/components/shells/AppShell', () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import InterviewPractice from '../InterviewPractice';

const started = (over = {}) => ({
  session_id: 9, interview_type: 'technical', target_role: 'Dev', difficulty: 'medium', question_count: 5,
  mode: 'text', voice_note: { en: 'Voice is not available right now, so this interview runs in text mode. Type your answers.',
    ar: 'الصوت غير متاح الآن، لذا تعمل هذه المقابلة بالنص. اكتب إجاباتك.' },
  current_question: { id: 1, index: 1, question: 'Tell me about Python' }, ...over,
});

const start = async (label: string, voice: string, role: string) => {
  render(<MemoryRouter><InterviewPractice /></MemoryRouter>);
  fireEvent.change(screen.getAllByRole('textbox')[0], { target: { value: role } });
  fireEvent.click(screen.getByRole('button', { name: voice }));
  fireEvent.click(screen.getByRole('button', { name: label }));
};

describe('InterviewPractice voice fallback', () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.toast.mockReset();
    mocks.lang = 'en';
  });

  it('switches to text mode and shows the English note when the server started a text session', async () => {
    mocks.apiRequest.mockResolvedValue(started());
    await start('Start Interview', 'Voice', 'Dev');
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith(expect.objectContaining({
      title: 'Text mode', description: expect.stringContaining('text mode') })));
    expect(mocks.apiRequest.mock.calls[0][1].body.mode).toBe('voice');
    expect(await screen.findByPlaceholderText('Type your answer here...')).toBeInTheDocument();
  });

  it('shows the Arabic note in Arabic', async () => {
    mocks.lang = 'ar';
    mocks.apiRequest.mockResolvedValue(started());
    await start('ابدأ المقابلة', 'صوتي', 'مطور');
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith(expect.objectContaining({
      title: 'وضع النص', description: expect.stringContaining('بالنص') })));
  });

  it('keeps voice mode when the server accepts it', async () => {
    mocks.apiRequest.mockResolvedValue(started({ mode: 'voice', voice_note: null }));
    await start('Start Interview', 'Voice', 'Dev');
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalled());
    expect(mocks.toast).not.toHaveBeenCalledWith(expect.objectContaining({ title: 'Text mode' }));
  });
});

class FakeRecorder {
  static last: FakeRecorder | null = null;
  state = 'inactive';
  ondataavailable: ((e: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  constructor() { FakeRecorder.last = this; }
  start() { this.state = 'recording'; }
  stop() { this.state = 'inactive'; this.onstop?.(); }
}

describe('InterviewPractice recording limits', () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.toast.mockReset();
    mocks.lang = 'en';
    (globalThis as any).MediaRecorder = FakeRecorder;
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true, value: { getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: vi.fn() }] }) },
    });
  });

  const openVoiceSession = async () => {
    mocks.apiRequest.mockImplementation(async (path: string) =>
      path === '/interviews/start/' ? started({ mode: 'voice', voice_note: null }) : { transcript: 'ok', next_question: null });
    await start('Start Interview', 'Voice', 'Dev');
    const mic = await screen.findByText('Press the microphone to record, then press again to stop');
    return mic.closest('div')!.parentElement!.parentElement!.querySelector('button.rounded-full') as HTMLButtonElement;
  };

  it('stops at 10 MB with a note and still sends the recording', async () => {
    const mic = await openVoiceSession();
    fireEvent.click(mic);
    await waitFor(() => expect(FakeRecorder.last?.state).toBe('recording'));
    FakeRecorder.last!.ondataavailable!({ data: new Blob([new Uint8Array(10 * 1024 * 1024)]) });
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith(expect.objectContaining({
      title: 'Recording stopped', description: expect.stringContaining('10 MB') })));
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledWith('/interviews/9/voice-answer/', expect.anything()));
    const form = mocks.apiRequest.mock.calls.find((c) => c[0] === '/interviews/9/voice-answer/')![1].formData as FormData;
    expect(form.get('duration_seconds')).not.toBeNull();
  });

  it('stops at 300 seconds with a note', async () => {
    const mic = await openVoiceSession();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      fireEvent.click(mic);
      await waitFor(() => expect(FakeRecorder.last?.state).toBe('recording'));
      vi.advanceTimersByTime(300 * 1000);
      await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith(expect.objectContaining({
        title: 'Recording stopped', description: expect.stringContaining('5-minute') })));
      expect(FakeRecorder.last?.state).toBe('inactive');
    } finally {
      vi.useRealTimers();
    }
  });
});

/** Spec 11 R18: the chat hands the reply's emotion to the Rasheed controller; thinking follows the real flow. */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { RasheedProvider, useRasheed } from '@/components/rashid/rasheed-state';

vi.mock('@/services/client', async (orig) => ({ ...(await orig<object>()), authFetch: vi.fn().mockResolvedValue({ ok: true, json: async () => [] }) }));
vi.mock('@/hooks/use-auth', () => ({ useAuth: () => ({ isAuthenticated: true, user: { id: 1 } }) }));
vi.mock('@/hooks/use-theme', () => ({ useTheme: () => ({ lang: 'en', dir: 'ltr' }) }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('@/components/rashid/MemoryPanel', () => ({ MemoryPanel: () => null }));

class FakeSocket {
  static last: FakeSocket | null = null;
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: ((e: unknown) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.last = this;
    setTimeout(() => this.onopen?.(), 0);
  }
  send() {}
  close() {}
}

import RashidChat from '../RashidChat';

function Probe() {
  const r = useRasheed();
  return <div data-testid="probe">{`${r.expression}|${r.isThinking ? 'thinking' : 'calm'}`}</div>;
}

function mount() {
  render(
    <RasheedProvider>
      <Probe />
      <MemoryRouter initialEntries={['/app/rashid/11111111-2222-3333-4444-555555555555']}>
        <Routes><Route path="/app/rashid/:conversationId" element={<RashidChat />} /></Routes>
      </MemoryRouter>
    </RasheedProvider>,
  );
}

const frame = (o: object) => act(() => { FakeSocket.last!.onmessage?.({ data: JSON.stringify(o) }); });

describe('RashidChat emotion', () => {
  beforeEach(() => {
    (globalThis as any).WebSocket = FakeSocket;
    Element.prototype.scrollIntoView = vi.fn();
  });

  it('thinks while a reply is in flight and shows the emotion of the reply', async () => {
    mount();
    await waitFor(() => expect(FakeSocket.last).not.toBeNull());
    await waitFor(() => expect(FakeSocket.last!.onmessage).not.toBeNull());
    frame({ type: 'message_received', status: 'processing' });
    expect(screen.getByTestId('probe').textContent).toBe('neutral|thinking');
    frame({ type: 'message', role: 'assistant', content: 'Well done', timestamp: 't', emotion: 'proud' });
    expect(screen.getByTestId('probe').textContent).toBe('proud|calm');
  });

  it('ignores an unknown emotion name and a reply without one', async () => {
    mount();
    await waitFor(() => expect(FakeSocket.last!.onmessage).not.toBeNull());
    frame({ type: 'message', role: 'assistant', content: 'a', timestamp: 't', emotion: 'furious' });
    expect(screen.getByTestId('probe').textContent).toBe('neutral|calm');
    frame({ type: 'message', role: 'assistant', content: 'b', timestamp: 't' });
    expect(screen.getByTestId('probe').textContent).toBe('neutral|calm');
  });

  it('stops thinking when the socket reports an error', async () => {
    mount();
    await waitFor(() => expect(FakeSocket.last!.onmessage).not.toBeNull());
    frame({ type: 'message_received', status: 'processing' });
    frame({ type: 'error', message: 'x' });
    expect(screen.getByTestId('probe').textContent).toBe('neutral|calm');
  });
});

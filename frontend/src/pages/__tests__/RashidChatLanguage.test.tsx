/** Rashid gets the UI language: in the socket URL (greeting) and with every message (tie-break). */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

const mocks = vi.hoisted(() => ({ lang: 'ar' as 'en' | 'ar', authFetch: vi.fn() }));

vi.mock('@/services/client', async (orig) => ({ ...(await orig<object>()), authFetch: mocks.authFetch }));
vi.mock('@/hooks/use-auth', () => ({ useAuth: () => ({ isAuthenticated: true, user: { id: 1 } }) }));
vi.mock('@/hooks/use-theme', () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === 'ar' ? 'rtl' : 'ltr' }) }));
vi.mock('@/components/Layout', () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('@/components/rashid/MemoryPanel', () => ({ MemoryPanel: () => null }));

class FakeSocket {
  static last: FakeSocket | null = null;
  readyState = 1;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: ((e: unknown) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.last = this;
    setTimeout(() => this.onopen?.(), 0);
  }
  send(data: string) { this.sent.push(data); }
  close() {}
}

import RashidChat from '../RashidChat';

describe('RashidChat language', () => {
  beforeEach(() => {
    (globalThis as any).WebSocket = FakeSocket;
    Element.prototype.scrollIntoView = vi.fn();
    mocks.authFetch.mockReset();
    mocks.authFetch.mockResolvedValue({ ok: true, json: async () => [] });
  });

  it('sends the UI language in the socket URL and with each message', async () => {
    mocks.lang = 'ar';
    render(<MemoryRouter initialEntries={['/app/rashid/11111111-2222-3333-4444-555555555555']}>
      <Routes><Route path="/app/rashid/:conversationId" element={<RashidChat />} /></Routes>
    </MemoryRouter>);
    await waitFor(() => expect(FakeSocket.last).not.toBeNull());
    expect(FakeSocket.last!.url).toContain('?lang=ar');
    await waitFor(() => expect(screen.getByRole('textbox')).toBeInTheDocument());
    const box = screen.getByRole('textbox');
    fireEvent.change(box, { target: { value: 'كيف أكتب سيرتي؟' } });
    fireEvent.keyPress(box, { key: 'Enter', code: 'Enter', charCode: 13 });
    await waitFor(() => expect(FakeSocket.last!.sent.length).toBeGreaterThan(0));
    const payload = JSON.parse(FakeSocket.last!.sent.at(-1)!);
    expect(payload).toMatchObject({ type: 'message', message: 'كيف أكتب سيرتي؟', language: 'ar' });
  });
});

/** Spec 05 task 4: the user sees what Rashid remembers and can delete one note or everything. */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';

const mocks = vi.hoisted(() => ({
  listMemory: vi.fn(),
  forgetMemory: vi.fn(),
  forgetAllMemory: vi.fn(),
  lang: 'en' as 'en' | 'ar',
}));
vi.mock('@/services/rashidMemory', () => ({ ...mocks }));
vi.mock('@/hooks/use-theme', () => ({ useTheme: () => ({ lang: mocks.lang }) }));

import { MemoryPanel } from '../MemoryPanel';

const item = (id: number, text: string) => ({ id, kind: 'goal', text, created_at: '2026-12-05T10:00:00Z' });

describe('MemoryPanel', () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === 'function' && 'mockReset' in m && (m as any).mockReset());
    mocks.lang = 'en';
  });

  it('shows saved notes and deletes one', async () => {
    mocks.listMemory
      .mockResolvedValueOnce({ items: [item(1, 'Be a data analyst'), item(2, 'Learn SQL')] })
      .mockResolvedValueOnce({ items: [item(2, 'Learn SQL')] });
    mocks.forgetMemory.mockResolvedValue({ deleted: 1 });
    render(<MemoryPanel />);
    expect(await screen.findByText(/Be a data analyst/)).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete this note' })[0]);
    await waitFor(() => expect(mocks.forgetMemory).toHaveBeenCalledWith(1));
    await waitFor(() => expect(screen.queryByText(/Be a data analyst/)).toBeNull());
  });

  it('deletes everything and shows the empty state', async () => {
    mocks.listMemory.mockResolvedValueOnce({ items: [item(1, 'x goal')] }).mockResolvedValueOnce({ items: [] });
    mocks.forgetAllMemory.mockResolvedValue({ deleted: 1 });
    render(<MemoryPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete everything' }));
    expect(await screen.findByText('Nothing is saved.')).toBeTruthy();
  });

  it('marks notes older than the limit as not used and states the privacy rules', async () => {
    mocks.listMemory.mockResolvedValue({ max_age_days: 180, items: [
      { ...item(1, 'Fresh goal'), in_use: true }, { ...item(2, 'Old goal'), in_use: false },
    ] });
    render(<MemoryPanel />);
    expect(await screen.findByText(/notes older than 180 days are not used/)).toBeTruthy();
    expect(screen.getAllByTestId('memory-unused')).toHaveLength(1);
    expect(screen.getByText(/never saves your CV text, e-mail or phone number/)).toBeTruthy();
  });

  it('is in Arabic and reports a load failure', async () => {
    mocks.lang = 'ar';
    mocks.listMemory.mockRejectedValue(new Error('x'));
    render(<MemoryPanel />);
    expect(screen.getByText('ما يتذكره رشيد عنك')).toBeTruthy();
    expect(await screen.findByRole('alert')).toBeTruthy();
  });
});

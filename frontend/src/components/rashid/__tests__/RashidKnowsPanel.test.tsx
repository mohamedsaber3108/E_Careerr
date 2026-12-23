/** Spec 11 task 7: the user sees what Rashid uses and changes their own choices. The server's answer is what shows. */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';

const mocks = vi.hoisted(() => ({ getRashidPrefs: vi.fn(), saveRashidPrefs: vi.fn(), lang: 'en' as 'en' | 'ar' }));
vi.mock('@/services/rashidPrefs', () => ({ getRashidPrefs: mocks.getRashidPrefs, saveRashidPrefs: mocks.saveRashidPrefs }));
vi.mock('@/hooks/use-theme', () => ({ useTheme: () => ({ lang: mocks.lang }) }));

import { RashidKnowsPanel } from '../RashidKnowsPanel';

const ROWS = [
  { category: 'user', label_en: 'Pages you visit and steps you take', label_ar: 'الصفحات التي تزورها', purpose: 'analytics',
    consent_granted: true, in_use: true },
  { category: 'search', label_en: 'Your searches', label_ar: 'عمليات البحث', purpose: 'analytics',
    consent_granted: false, in_use: false },
];

// Like the server: the rows say "muted" from the saved prefs.
const payload = (over: Record<string, unknown> = {}, prefs: Record<string, unknown> = {}) => {
  const merged = {
    enabled: true, talkativeness: 'helpful', position: 'end', size: 'm', voice: false, dialect: 'msa',
    cosmetic_theme: '', muted_categories: [] as string[], ...prefs,
  };
  return {
    prefs: merged,
    options: {
      talkativeness: ['silent', 'helpful', 'chatty'], position: ['start', 'end'], size: ['s', 'm', 'l'],
      dialect: ['msa', 'egyptian', 'gulf'], cosmetic_themes: [],
    },
    voice_available: false,
    reactions_enabled: true,
    knows: ROWS.map((r) => ({ ...r, muted: merged.muted_categories.includes(r.category) })),
    ...over,
  };
};

describe('RashidKnowsPanel', () => {
  beforeEach(() => {
    mocks.getRashidPrefs.mockReset();
    mocks.saveRashidPrefs.mockReset();
    mocks.lang = 'en';
  });

  it('lists the categories, says which are not allowed by consent, and mutes one on request', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload());
    mocks.saveRashidPrefs.mockResolvedValue(payload({}, { muted_categories: ['user'] }));
    render(<RashidKnowsPanel />);
    expect(await screen.findByText('Pages you visit and steps you take')).toBeTruthy();
    expect(screen.getByTestId('no-consent-search')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Pages you visit and steps you take: allowed'));
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenCalledWith({ muted_categories: ['user'] }));
    await waitFor(() => expect((screen.getByLabelText('Pages you visit and steps you take: allowed') as HTMLInputElement).checked).toBe(false));
  });

  it('turns a muted category back on', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload({}, { muted_categories: ['user', 'search'] }));
    mocks.saveRashidPrefs.mockResolvedValue(payload({}, { muted_categories: ['search'] }));
    render(<RashidKnowsPanel />);
    fireEvent.click(await screen.findByLabelText('Pages you visit and steps you take: allowed'));
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenCalledWith({ muted_categories: ['search'] }));
  });

  it('saves talkativeness, position, size and dialect', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload());
    mocks.saveRashidPrefs.mockResolvedValue(payload());
    render(<RashidKnowsPanel />);
    await screen.findByText('How talkative');
    fireEvent.change(screen.getByLabelText('How talkative'), { target: { value: 'silent' } });
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenLastCalledWith({ talkativeness: 'silent' }));
    fireEvent.change(screen.getByLabelText('Position'), { target: { value: 'start' } });
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenLastCalledWith({ position: 'start' }));
    fireEvent.change(screen.getByLabelText('Size'), { target: { value: 'l' } });
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenLastCalledWith({ size: 'l' }));
    fireEvent.change(screen.getByLabelText('Arabic style of the short messages'), { target: { value: 'egyptian' } });
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenLastCalledWith({ dialect: 'egyptian' }));
  });

  it('switches Rashid off', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload());
    mocks.saveRashidPrefs.mockResolvedValue(payload({}, { enabled: false }));
    render(<RashidKnowsPanel />);
    fireEvent.click(await screen.findByLabelText('Rashid reacts to me'));
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenCalledWith({ enabled: false }));
  });

  it('keeps the voice switch disabled while voice is not available, and hides the theme when none is allowed', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload());
    render(<RashidKnowsPanel />);
    const voice = (await screen.findByLabelText(/^Voice/)) as HTMLInputElement;
    expect(voice.disabled).toBe(true);
    expect(screen.queryByLabelText('Theme')).toBeNull();
  });

  it('shows the theme choice when the plan allows one', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload({ options: { talkativeness: ['helpful'], position: ['end'], size: ['m'], dialect: ['msa'], cosmetic_themes: ['ramadan'] } }));
    mocks.saveRashidPrefs.mockResolvedValue(payload());
    render(<RashidKnowsPanel />);
    fireEvent.change(await screen.findByLabelText('Theme'), { target: { value: 'ramadan' } });
    await waitFor(() => expect(mocks.saveRashidPrefs).toHaveBeenCalledWith({ cosmetic_theme: 'ramadan' }));
  });

  it('says so when automatic reactions are off', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload({ reactions_enabled: false }));
    render(<RashidKnowsPanel />);
    expect(await screen.findByText(/automatic reactions are off/i)).toBeTruthy();
  });

  it('shows an error when the settings cannot be loaded or saved, and keeps what was shown', async () => {
    mocks.getRashidPrefs.mockResolvedValue(payload());
    mocks.saveRashidPrefs.mockRejectedValue(new Error('x'));
    render(<RashidKnowsPanel />);
    fireEvent.click(await screen.findByLabelText('Rashid reacts to me'));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect((screen.getByLabelText('Rashid reacts to me') as HTMLInputElement).checked).toBe(true);
  });

  it('shows an error when loading fails', async () => {
    mocks.getRashidPrefs.mockRejectedValue(new Error('x'));
    render(<RashidKnowsPanel />);
    expect(await screen.findByRole('alert')).toBeTruthy();
  });

  it('is Arabic and right to left in an Arabic page', async () => {
    mocks.lang = 'ar';
    mocks.getRashidPrefs.mockResolvedValue(payload());
    const { container } = render(<RashidKnowsPanel />);
    expect(await screen.findByText('الصفحات التي تزورها')).toBeTruthy();
    expect(container.querySelector('details')!.getAttribute('dir')).toBe('rtl');
    expect(screen.getByLabelText('درجة الكلام')).toBeTruthy();
  });
});

import { useCallback, useEffect, useState } from 'react';
import { useTheme } from '@/hooks/use-theme';
import {
  getRashidPrefs,
  saveRashidPrefs,
  type RashidPrefs,
  type RashidPrefsPayload,
} from '@/services/rashidPrefs';

type Pair = { en: string; ar: string };

const TALK: Record<string, Pair> = {
  silent: { en: 'Silent', ar: 'صامت' },
  helpful: { en: 'Helpful', ar: 'مساعد' },
  chatty: { en: 'Chatty', ar: 'كثير الكلام' },
};
const POSITION: Record<string, Pair> = {
  start: { en: 'Start side', ar: 'جهة البداية' },
  end: { en: 'End side', ar: 'جهة النهاية' },
};
const SIZE: Record<string, Pair> = {
  s: { en: 'Small', ar: 'صغير' },
  m: { en: 'Medium', ar: 'متوسط' },
  l: { en: 'Large', ar: 'كبير' },
};
const DIALECT: Record<string, Pair> = {
  msa: { en: 'Modern Standard Arabic', ar: 'الفصحى المبسطة' },
  egyptian: { en: 'Egyptian', ar: 'المصرية' },
  gulf: { en: 'Gulf', ar: 'الخليجية' },
};

/**
 * "What Rashid knows" and the person's own choices (spec 11 task 7, R6 and R7). It lists the kinds of activity
 * Rashid reacts to, whether the person allowed each one in the cookie settings, and a switch to turn each off. Below
 * that: on or off, how talkative, where, how big, voice, dialect and theme. Every change is saved on the server and
 * the server's answer is what the page shows. Nothing here shows the content of any event.
 */
export function RashidKnowsPanel() {
  const { lang } = useTheme();
  const isAr = lang === 'ar';
  const tr = (p: Pair) => (isAr ? p.ar : p.en);
  const [data, setData] = useState<RashidPrefsPayload | null>(null);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setData(await getRashidPrefs());
      setError(false);
    } catch {
      setError(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const save = async (changes: Partial<RashidPrefs>) => {
    setBusy(true);
    try {
      setData(await saveRashidPrefs(changes));
      setError(false);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  const toggleCategory = (category: string, mute: boolean) => {
    if (!data) return;
    const rest = data.prefs.muted_categories.filter((c) => c !== category);
    void save({ muted_categories: mute ? [...rest, category] : rest });
  };

  const selectField = (
    id: string,
    label: Pair,
    value: string,
    values: string[],
    names: Record<string, Pair>,
    onChange: (v: string) => void,
  ) => (
    <div className="flex items-center justify-between gap-3">
      <label htmlFor={id}>{tr(label)}</label>
      <select
        id={id}
        value={value}
        disabled={busy}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-md border bg-background px-2 py-1"
      >
        {values.map((v) => (
          <option key={v} value={v}>{names[v] ? tr(names[v]) : v}</option>
        ))}
      </select>
    </div>
  );

  return (
    <details className="px-4 py-3 border-b text-sm" dir={isAr ? 'rtl' : 'ltr'} data-testid="rashid-knows">
      <summary className="cursor-pointer font-medium">
        {isAr ? 'ما يعرفه رشيد وخياراتك' : 'What Rashid knows and your choices'}
      </summary>
      {error && (
        <p role="alert" className="mt-2 text-destructive">
          {isAr ? 'تعذّر تحميل أو حفظ الإعدادات.' : 'Could not load or save your settings.'}
        </p>
      )}
      {data && (
        <div className="mt-2 space-y-4">
          {!data.reactions_enabled && (
            <p className="text-xs text-muted-foreground">
              {isAr
                ? 'ردود رشيد التلقائية متوقفة الآن، ولن يتفاعل مع نشاطك حتى تُفعَّل.'
                : "Rashid's automatic reactions are off right now. He does not react to your activity."}
            </p>
          )}
          <section aria-label={isAr ? 'ما يستخدمه رشيد' : 'What Rashid uses'}>
            <p className="text-xs text-muted-foreground">
              {isAr
                ? 'هذه أنواع النشاط التي قد يتفاعل معها رشيد. لا يرى محتواها. أوقف أي نوع تريده.'
                : 'These are the kinds of activity Rashid may react to. He does not see the content. Turn off any kind you like.'}
            </p>
            <ul className="mt-2 space-y-2">
              {data.knows.map((row) => (
                <li key={row.category} className="flex items-start justify-between gap-3">
                  <span>
                    {isAr ? row.label_ar : row.label_en}
                    {!row.consent_granted && (
                      <span className="ms-2 text-xs text-muted-foreground" data-testid={`no-consent-${row.category}`}>
                        {isAr ? '(غير مسموح في إعدادات الكوكيز، لا يُستخدم)' : '(not allowed in your cookie settings, so not used)'}
                      </span>
                    )}
                  </span>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={!row.muted}
                      disabled={busy}
                      onChange={(e) => toggleCategory(row.category, !e.target.checked)}
                      aria-label={(isAr ? row.label_ar : row.label_en) + (isAr ? ': مسموح' : ': allowed')}
                    />
                    <span className="text-xs">{row.muted ? (isAr ? 'متوقف' : 'Off') : (isAr ? 'يعمل' : 'On')}</span>
                  </label>
                </li>
              ))}
            </ul>
          </section>

          <section aria-label={isAr ? 'خياراتك' : 'Your choices'} className="space-y-2">
            <label className="flex items-center justify-between gap-3">
              <span>{isAr ? 'رشيد يتفاعل معي' : 'Rashid reacts to me'}</span>
              <input
                type="checkbox"
                checked={data.prefs.enabled}
                disabled={busy}
                onChange={(e) => void save({ enabled: e.target.checked })}
              />
            </label>
            {selectField('rk-talk', { en: 'How talkative', ar: 'درجة الكلام' }, data.prefs.talkativeness,
              data.options.talkativeness, TALK, (v) => void save({ talkativeness: v as RashidPrefs['talkativeness'] }))}
            {selectField('rk-pos', { en: 'Position', ar: 'المكان' }, data.prefs.position,
              data.options.position, POSITION, (v) => void save({ position: v as RashidPrefs['position'] }))}
            {selectField('rk-size', { en: 'Size', ar: 'الحجم' }, data.prefs.size,
              data.options.size, SIZE, (v) => void save({ size: v as RashidPrefs['size'] }))}
            {selectField('rk-dialect', { en: 'Arabic style of the short messages', ar: 'أسلوب الرسائل القصيرة بالعربية' },
              data.prefs.dialect, data.options.dialect, DIALECT, (v) => void save({ dialect: v as RashidPrefs['dialect'] }))}
            <label className="flex items-center justify-between gap-3">
              <span>
                {isAr ? 'الصوت' : 'Voice'}
                {!data.voice_available && (
                  <span className="ms-2 text-xs text-muted-foreground">{isAr ? '(غير متاح بعد)' : '(not available yet)'}</span>
                )}
              </span>
              <input
                type="checkbox"
                checked={data.prefs.voice}
                disabled={busy || !data.voice_available}
                onChange={(e) => void save({ voice: e.target.checked })}
              />
            </label>
            {data.options.cosmetic_themes.length > 0 && (
              <div className="flex items-center justify-between gap-3">
                <label htmlFor="rk-theme">{isAr ? 'المظهر' : 'Theme'}</label>
                <select
                  id="rk-theme"
                  value={data.prefs.cosmetic_theme}
                  disabled={busy}
                  onChange={(e) => void save({ cosmetic_theme: e.target.value })}
                  className="rounded-md border bg-background px-2 py-1"
                >
                  <option value="">{isAr ? 'بدون' : 'None'}</option>
                  {data.options.cosmetic_themes.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </div>
            )}
          </section>
        </div>
      )}
    </details>
  );
}

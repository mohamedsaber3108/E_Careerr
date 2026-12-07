import { useCallback, useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useTheme } from '@/hooks/use-theme';
import { forgetAllMemory, forgetMemory, listMemory, type MemoryItem } from '@/services/rashidMemory';

const KIND_EN: Record<string, string> = { goal: 'Goal', advice: 'Advice', progress: 'Progress' };
const KIND_AR: Record<string, string> = { goal: 'هدف', advice: 'نصيحة', progress: 'تقدّم' };

/** Lists what Rashid remembers about the user and lets them delete any note or all of them. */
export function MemoryPanel() {
  const { lang } = useTheme();
  const isAr = lang === 'ar';
  const [items, setItems] = useState<MemoryItem[] | null>(null);
  const [maxAge, setMaxAge] = useState<number | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await listMemory();
      setItems(data.items);
      setMaxAge(data.max_age_days ?? null);
      setError(false);
    } catch {
      setError(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const forget = async (id: number) => {
    try { await forgetMemory(id); await load(); } catch { setError(true); }
  };
  const forgetAll = async () => {
    try { await forgetAllMemory(); await load(); } catch { setError(true); }
  };

  return (
    <details className="px-4 py-3 border-b text-sm" dir={isAr ? 'rtl' : 'ltr'}>
      <summary className="cursor-pointer font-medium">{isAr ? 'ما يتذكره رشيد عنك' : 'What Rashid remembers'}</summary>
      <p className="mt-2 text-xs text-muted-foreground">
        {isAr
          ? `رشيد لا يحفظ نص سيرتك الذاتية ولا بريدك أو رقم هاتفك. ما تحذفه لا يُستخدم مرة أخرى${maxAge ? `، والملاحظات الأقدم من ${maxAge} يومًا لا تُستخدم` : ''}.`
          : `Rashid never saves your CV text, e-mail or phone number. A note you delete is never used again${maxAge ? `, and notes older than ${maxAge} days are not used` : ''}.`}
      </p>
      {error && <p role="alert" className="mt-2 text-destructive">{isAr ? 'تعذّر تحميل الذاكرة.' : 'Could not load your memory.'}</p>}
      {items && items.length === 0 && (
        <p className="mt-2 text-muted-foreground">{isAr ? 'لا يوجد شيء محفوظ.' : 'Nothing is saved.'}</p>
      )}
      <ul className="mt-2 space-y-2">
        {(items ?? []).map((m) => (
          <li key={m.id} className="flex items-start gap-2">
            <span className="flex-1">
              <strong>{(isAr ? KIND_AR : KIND_EN)[m.kind] ?? m.kind}:</strong> {m.text}
              {m.in_use === false && (
                <span className="ms-2 text-xs text-muted-foreground" data-testid="memory-unused">
                  {isAr ? '(قديمة، لا تُستخدم)' : '(old, not used)'}
                </span>
              )}
            </span>
            <button type="button" onClick={() => forget(m.id)} className="p-1 text-muted-foreground hover:text-destructive"
              aria-label={isAr ? 'احذف هذه الملاحظة' : 'Delete this note'}>
              <Trash2 className="h-4 w-4" />
            </button>
          </li>
        ))}
      </ul>
      {items && items.length > 0 && (
        <Button size="sm" variant="outline" className="mt-2" onClick={forgetAll}>
          {isAr ? 'احذف كل شيء' : 'Delete everything'}
        </Button>
      )}
    </details>
  );
}

import { useTranslation } from "react-i18next";
import { RasheedAvatar } from "./RasheedAvatar";
import { employerMessageI18nKey, type EmployerMessageKey } from "./rasheed-modes";

/**
 * A short note from Rasheed in the employer area (spec 11 R17). The text is one of the fixed employer messages, in
 * the page language. It explains a ranking or a list and always says that a person decides; it never makes or
 * suggests a hiring decision. It is static text: it does not depend on the AI model and shows with no model key.
 */
export function RasheedEmployerNote({ messageKey }: { messageKey: EmployerMessageKey }) {
  const { t } = useTranslation();
  return (
    <aside
      data-testid="rasheed-employer-note"
      aria-label={t("rashidEmployer.title")}
      className="mb-4 flex items-start gap-3 rounded-xl border bg-muted/40 p-3"
    >
      <RasheedAvatar size={40} ring={false} />
      <div className="text-sm">
        <p className="font-medium">{t("rashidEmployer.title")}</p>
        <p className="text-muted-foreground">{t(employerMessageI18nKey(messageKey))}</p>
      </div>
    </aside>
  );
}

export default RasheedEmployerNote;

import { Link } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { copyFor } from "./copy";

interface Props {
  company?: { name: string; slug: string; industry?: string; snippet?: string } | null;
  openRoles?: number | null;
  isAr: boolean;
}

/** Company snapshot: only facts the API actually returned; unknown ones are left out. */
export function CompanySnapshot({ company, openRoles, isAr }: Props) {
  const t = copyFor(isAr);
  if (!company) return null;
  return (
    <Card>
      <CardContent className="p-5 space-y-2">
        <h2 className="text-heading-3">{company.name}</h2>
        {company.industry && <p className="text-caption text-muted-foreground">{company.industry}</p>}
        {company.snippet && <p className="text-caption text-muted-foreground leading-relaxed">{company.snippet}</p>}
        {typeof openRoles === "number" && openRoles > 0 && (
          <p className="text-caption"><span className="text-muted-foreground">{t.openRoles}: </span>{openRoles}</p>
        )}
        <Link to={`/app/companies/${company.slug}`} className="text-caption text-primary link-underline">
          {t.viewCompany}
        </Link>
      </CardContent>
    </Card>
  );
}

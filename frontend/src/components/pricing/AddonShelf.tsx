import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useTheme } from "@/hooks/use-theme";
import { createAddonOrder, createPaymentSession, formatMoney } from "@/services/billing";
import { launchHostedCheckout } from "@/services/hostedCheckout";
import { getCatalogueData } from "@/services/catalogue";

/**
 * Active add-ons and bundles from the public catalogue. The price and what each gives are always shown.
 * A Buy button appears only when the server reports purchase open (checkout and addon_checkout on, PAYMENTS_ENABLED true).
 * Otherwise nothing about buying is shown. Bundles have no order endpoint yet, so they are information only.
 */
export function AddonShelf({ audience }: { audience: "individual" | "employer" }) {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const q = useQuery({ queryKey: ["public-catalogue-data", audience], queryFn: () => getCatalogueData(audience), retry: false });
  const buy = useMutation({
    mutationFn: async (slug: string) => {
      const order = await createAddonOrder(slug);
      const session = await createPaymentSession(order.order);
      await launchHostedCheckout(session); // opens the gateway's hosted payment page
      return order;
    },
    onSuccess: (o) => setMessage({ ok: true, text: t("pricingCatalogue.addonOrderCreated", { ref: o.order, amount: formatMoney(o.amount, o.currency) }) }),
    onError: () => setMessage({ ok: false, text: t("pricingCatalogue.addonOrderFailed") }),
  });
  const data = q.data;
  if (!data || (data.addons.length === 0 && data.bundles.length === 0)) return null;
  const name = (en: string, ar: string) => (lang === "ar" && ar ? ar : en);
  const canBuy = data.purchase.addons;
  return (
    <section aria-labelledby={`addons-${audience}`} className="mb-8" data-testid="addon-shelf">
      <h2 id={`addons-${audience}`} className="text-heading-3 mb-3">{t("pricingCatalogue.addonInfoTitle")}</h2>
      {message && (
        <p role={message.ok ? "status" : "alert"} className={`mb-3 text-body ${message.ok ? "" : "text-destructive"}`}>{message.text}</p>
      )}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
        {data.addons.map((a) => (
          <Card key={a.slug} data-testid={`shelf-addon-${a.slug}`}>
            <CardHeader><CardTitle className="text-body-lg">{name(a.name_en, a.name_ar)}</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-2">
              <p className="font-mono-data text-lg">{formatMoney(a.amount, a.currency)}</p>
              <ul className="text-caption text-muted-foreground">
                {a.grants.map((g) => <li key={g.key}>{name(g.label_en, g.label_ar)} +{g.amount}</li>)}
                {a.duration_days ? <li>{t("pricingCatalogue.durationDays", { count: a.duration_days })}</li> : null}
              </ul>
              {canBuy && (
                <Button className="mt-2 gap-2" disabled={buy.isPending} onClick={() => { setMessage(null); buy.mutate(a.slug); }}>
                  {buy.isPending && buy.variables === a.slug && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
                  {buy.isPending && buy.variables === a.slug ? t("pricingCatalogue.buying") : t("pricingCatalogue.buyAddon")}
                </Button>
              )}
            </CardContent>
          </Card>
        ))}
        {data.bundles.map((b) => (
          <Card key={b.slug} data-testid={`shelf-bundle-${b.slug}`}>
            <CardHeader><CardTitle className="text-body-lg">{name(b.name_en, b.name_ar)}</CardTitle></CardHeader>
            <CardContent>
              <p className="font-mono-data text-lg">{formatMoney(b.amount, b.currency)}</p>
              <p className="mt-2 text-caption text-muted-foreground">
                {t("pricingCatalogue.bundleIncludes")}: {b.items.map((i) => `${i.name_en} ×${i.quantity}`).join(", ")}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}

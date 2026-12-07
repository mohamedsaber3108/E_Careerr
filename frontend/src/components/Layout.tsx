import { AuthNavbar } from "./AuthNavbar";
import { Footer } from "./Footer";
import { PageTransition } from "./motion";
import { LayoutGroup } from "framer-motion";
import { useTheme } from "@/hooks/use-theme";

export function Layout({ children }: { children: React.ReactNode }) {
  const { lang } = useTheme();
  return (
    <LayoutGroup>
      <div className="min-h-screen flex flex-col">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:z-[100] focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground"
        >
          {lang === "ar" ? "تخطَّ إلى المحتوى" : "Skip to content"}
        </a>
        <AuthNavbar />
        <main id="main-content" tabIndex={-1} className="flex-1 focus:outline-none">
          <PageTransition>{children}</PageTransition>
        </main>
        <Footer />
      </div>
    </LayoutGroup>
  );
}

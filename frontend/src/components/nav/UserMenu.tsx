import { Link } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { CheckCircle2, LogOut, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export interface UserMenuItem {
  to: string;
  label: string;
  labelAr: string;
  icon: React.ComponentType<{ className?: string }>;
}

interface Props {
  user: { name: string; email: string };
  isEmployer: boolean;
  isAr: boolean;
  reduced: boolean | null;
  items: UserMenuItem[];
  signOut: () => void;
}

/** Signed-in account menu. Loaded only for signed-in users (see AuthNavbar), so visitors never download it. */
export default function UserMenu({ user, isEmployer, isAr, reduced, items, signOut }: Props) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" className="ms-1 rounded-lg gap-2 h-9 px-2.5">
          <AnimatePresence>
            <motion.span
              className="hidden lg:flex items-center gap-1 text-caption font-medium text-foreground/70"
              initial={reduced ? {} : { opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.3, delay: 0.1 }}
            >
              {user.name.split(" ")[0]}
              <CheckCircle2 className="h-3 w-3 text-success" />
            </motion.span>
          </AnimatePresence>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <div className="px-3 py-2.5">
          <div className="flex items-center gap-2 mb-1">
            <CheckCircle2 className="h-3.5 w-3.5 text-success shrink-0" />
            <p className="text-body font-medium truncate">{user.name}</p>
          </div>
          <p className="text-caption text-muted-foreground truncate ps-5.5">{user.email}</p>
        </div>
        <DropdownMenuSeparator />
        {/* Candidate personal profile — individual context only. An
            employer's profile/company management lives in the
            employer account menu items below (Company & Profile). */}
        {!isEmployer && (
          <>
            <DropdownMenuItem asChild>
              <Link to="/app/profile" className="cursor-pointer">
                <User className="h-3.5 w-3.5 me-2" />
                {isAr ? "الملف الشخصي" : "Profile"}
              </Link>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
          </>
        )}
        {items.map((item) => (
          <DropdownMenuItem key={item.to} asChild>
            <Link to={item.to} className="cursor-pointer">
              <item.icon className="h-3.5 w-3.5 me-2" />
              {isAr ? item.labelAr : item.label}
            </Link>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={signOut} className="text-destructive cursor-pointer">
          <LogOut className="h-3.5 w-3.5 me-2 rtl:-scale-x-100" />
          {isAr ? "تسجيل الخروج" : "Sign out"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

import { useT } from "../i18n";
import { ButtonLink } from "../components/ui/Button";
import { EmptyState } from "../components/ui/States";

export function NotFoundPage() {
  const t = useT();
  return <EmptyState title={t.errors.notFoundTitle} body={t.errors.notFoundBody} action={<ButtonLink to="/">{t.errors.goHome}</ButtonLink>} />;
}

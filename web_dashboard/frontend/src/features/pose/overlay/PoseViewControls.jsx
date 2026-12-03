import { useI18n } from "@/core/i18n";
/**
 * PoseViewControls
 * Extra controls for the pose view.
 */
import { Button } from "@/components/ui/button";

export default function PoseViewControls({ onReset }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="outline" size="sm" onClick={onReset}>
        {t("pose.reset")}
      </Button>
      <span className="text-xs text-muted-foreground">
        {t("pose.sidebarHint")}
      </span>
    </div>
  );
}
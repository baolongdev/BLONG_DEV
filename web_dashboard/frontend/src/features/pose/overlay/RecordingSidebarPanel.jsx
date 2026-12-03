"use client";

import { useI18n } from "@/core/i18n";

import { useRef } from "react";
import {
  Circle,
  Download,
  Pause,
  Play,
  Square,
  SkipBack,
  SkipForward,
  Upload,
  Radio,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { SliderField } from "@/components/ui/slider-field";
import { SIDEBAR_ACCORDION } from "@/features/pose/constants/sidebarAccordion";
import { downloadRecordingClip } from "@/features/pose/constants/poseRecordingFormat";
import { cn } from "@/lib/utils";

function TransportButton({ children, onClick, disabled, title, active }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0}>
          <Button type="button" size="icon" variant="ghost"
            className={cn(
              "h-8 w-8 shrink-0 rounded-sm bg-muted/50 text-muted-foreground hover:bg-foreground/10 hover:text-foreground disabled:opacity-40",
              active && "bg-muted text-foreground",
            )}
            onClick={onClick} disabled={disabled} aria-label={title}>
            {children}
          </Button>
        </span>
      </TooltipTrigger>
      <TooltipContent className="text-[11px] leading-snug">{title}</TooltipContent>
    </Tooltip>
  );
}

/**
 * RecordingSidebarPanel — ghi khớp, nhập/xuất file JSON, phát lại có step.
 */
export default function RecordingSidebarPanel({
  isRecording,
  recordingFrameCount,
  onStartRecording,
  onStopRecording,
  clip,
  frameIndex,
  frameCount,
  durationMs,
  currentTimeMs,
  isReplayMode,
  isPlaying,
  loadError,
  onPlay,
  onPause,
  onStop,
  onStepBack,
  onStepForward,
  onSeek,
  onFollowLive,
  onLoadFile,
  onExport,
  onClear,
}) {
  const { t } = useI18n();
  const fileInputRef = useRef(null);
  const hasClip = frameCount > 0;

  const formatTime = (ms) => {
    const s = ms / 1000;
    return `${s.toFixed(2)}s`;
  };

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") onLoadFile(reader.result);
    };
    reader.readAsText(file);
    e.target.value = "";
  };

  return (
    <Accordion
      type="multiple"
      defaultValue={["record", "playback"]}
      className={SIDEBAR_ACCORDION.level2(0)}
    >
      <AccordionItem value="record">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.recordSection")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <div className="flex flex-wrap gap-2">
            {!isRecording ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="h-8 gap-1.5 text-xs"
                onClick={onStartRecording}
                disabled={isPlaying}
              >
                <Circle className="h-3.5 w-3.5 fill-destructive text-destructive" />
                {t("pose.startRec")}
              </Button>
            ) : (
              <Button
                type="button"
                size="sm"
                variant="default"
                className="h-8 gap-1.5 text-xs"
                onClick={onStopRecording}
              >
                <Square className="h-3.5 w-3.5" />
                {t("pose.stopRec", { n: recordingFrameCount })}
              </Button>
            )}
            {hasClip && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="h-8 gap-1 text-xs"
                onClick={() => downloadRecordingClip(clip)}
              >
                <Download className="h-3.5 w-3.5" />
                {t("pose.downloadFile")}
              </Button>
            )}
          </div>
        </AccordionContent>
      </AccordionItem>

      <AccordionItem value="playback">
        <AccordionTrigger className={SIDEBAR_ACCORDION.level2Trigger}>
          {t("pose.replaySection")}
        </AccordionTrigger>
        <AccordionContent className={SIDEBAR_ACCORDION.level2Content}>
          <input
            ref={fileInputRef}
            type="file"
            accept=".json,application/json"
            className="hidden"
            onChange={handleFileChange}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-8 gap-1.5 text-xs"
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload className="h-3.5 w-3.5" />
              {t("pose.importFile")}
            </Button>
            {hasClip && (
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-8 text-xs"
                  onClick={onExport}
                >
                  {t("pose.exportJson")}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-8 text-xs"
                  onClick={onClear}
                >
                  {t("pose.clearClip")}
                </Button>
              </>
            )}
          </div>

          {loadError && (
            <p className="text-xs text-destructive">{loadError}</p>
          )}

          {hasClip && (
            <Accordion
              type="multiple"
              defaultValue={["transport"]}
              className={SIDEBAR_ACCORDION.level3(1)}
            >
              <AccordionItem value="transport">
                <AccordionTrigger className={SIDEBAR_ACCORDION.level3Trigger}>
                  {t("pose.transport")}
                </AccordionTrigger>
                <AccordionContent className={SIDEBAR_ACCORDION.level3Content}>
                  <div
                    className={cn(
                      "mb-2 rounded border px-2 py-1.5 text-xs",
                      isReplayMode
                        ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:border-amber-500/25 dark:text-amber-300"
                        : "border-border/50 bg-muted/30 text-muted-foreground",
                    )}
                  >
                    {isReplayMode ? (
                      <span className="inline-flex items-center gap-1 font-medium">
                        <Radio className="h-3 w-3" />
                        {t("pose.replaying", { cur: frameIndex + 1, total: frameCount, time: formatTime(currentTimeMs) })} / {formatTime(durationMs)}
                      </span>
                    ) : (
                      <span>{t("pose.followingLive")}</span>
                    )}
                  </div>

                  <div className="flex items-center justify-center gap-1.5">
                    <TransportButton
                      onClick={onStepBack}
                      disabled={!hasClip || frameIndex <= 0}
                      title={t("pose.stepBack")}
                    >
                      <SkipBack className="h-4 w-4" />
                    </TransportButton>

                    {isPlaying ? (
                      <TransportButton onClick={onPause} title={t("common.pause")} active>
                        <Pause className="h-4 w-4" />
                      </TransportButton>
                    ) : (
                      <TransportButton
                        onClick={onPlay}
                        disabled={!hasClip}
                        title={t("common.play")}
                        active={isReplayMode && !isPlaying && frameIndex < frameCount - 1}
                      >
                        <Play className="h-4 w-4" />
                      </TransportButton>
                    )}

                    <TransportButton onClick={onStop} disabled={!hasClip} title={t("pose.stopToStart")}>
                      <Square className="h-4 w-4" />
                    </TransportButton>

                    <TransportButton
                      onClick={onStepForward}
                      disabled={!hasClip || frameIndex >= frameCount - 1}
                      title={t("pose.stepForward")}
                    >
                      <SkipForward className="h-4 w-4" />
                    </TransportButton>
                  </div>

                  <div className="pt-1">
                    <SliderField
                      label={t("pose.frameLabel")}
                      min={0}
                      max={Math.max(0, frameCount - 1)}
                      step={1}
                      value={frameIndex}
                      onChange={onSeek}
                      disabled={!hasClip}
                      format={(v) => `${v + 1} / ${frameCount}`}
                      minLabel="1"
                      maxLabel={String(frameCount)}
                    />
                  </div>

                  <Button
                    type="button"
                    size="sm"
                    variant={isReplayMode ? "outline" : "secondary"}
                    className="mt-1 h-7 w-full text-xs"
                    onClick={onFollowLive}
                    disabled={!isReplayMode}
                  >
                    {t("pose.followLive")}
                  </Button>
                </AccordionContent>
              </AccordionItem>
            </Accordion>
          )}

          {hasClip && (
            <p className="text-xs text-muted-foreground">
              {t("pose.recordDoneHint")}
            </p>
          )}
        </AccordionContent>
      </AccordionItem>
    </Accordion>
  );
}

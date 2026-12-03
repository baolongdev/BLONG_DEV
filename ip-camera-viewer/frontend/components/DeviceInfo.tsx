"use client";

import { useCallback, useEffect, useState } from "react";
import { Cpu, RefreshCw, Video, Usb, Cable, Compass } from "lucide-react";
import { getSystemInfo, type SystemInfo } from "@/lib/api";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";

export default function DeviceInfo() {
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setInfo(await getSystemInfo());
    } catch {
      setInfo(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (!info) return null;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Cpu className="size-4" /> Thiết bị
        </CardTitle>
        <CardDescription>{info.model}</CardDescription>
        <CardAction>
          <Button
            variant="ghost"
            size="icon"
            onClick={load}
            disabled={loading}
            aria-label="Làm mới"
          >
            <RefreshCw className={loading ? "animate-spin" : ""} />
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div className="text-muted-foreground grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
          <span>OS</span>
          <span className="text-foreground">{info.os}</span>
          <span>Kernel</span>
          <span className="text-foreground font-mono">{info.kernel}</span>
          <span>RAM</span>
          <span className="text-foreground">
            {Math.round(info.memory.freeMb / 1024)} /{" "}
            {Math.round(info.memory.totalMb / 1024)} GB trống
          </span>
          {Object.entries(info.network).map(([name, ip]) => (
            <span key={name} className="contents">
              <span>{name}</span>
              <span className="text-foreground font-mono">{ip}</span>
            </span>
          ))}
        </div>

        {info.videoDevices.filter((d) => d.streamable).length > 0 && (
          <>
            <Separator />
            <div className="space-y-2">
              <p className="text-muted-foreground flex items-center gap-1.5 text-xs font-medium">
                <Video className="size-3.5" /> Camera (
                {info.videoDevices.filter((d) => d.streamable).length} kênh)
              </p>
              <div className="flex flex-wrap gap-1.5">
                {info.videoDevices
                  .filter((d) => d.streamable)
                  .map((d) => (
                    <Badge
                      key={d.device}
                      variant={d.kind === "depth" ? "default" : "secondary"}
                      className="font-mono text-[11px]"
                      title={d.name}
                    >
                      {d.device.replace("/dev/", "")} · {d.kind}
                    </Badge>
                  ))}
              </div>
            </div>
          </>
        )}

        {info.imuSensors.length > 0 && (
          <>
            <Separator />
            <div className="space-y-2">
              <p className="text-muted-foreground flex items-center gap-1.5 text-xs font-medium">
                <Compass className="size-3.5" /> IMU ({info.imuSensors.length})
              </p>
              <div className="flex flex-wrap gap-1.5">
                {info.imuSensors.map((s) => (
                  <Badge
                    key={s}
                    variant="secondary"
                    className="font-mono text-[11px]"
                  >
                    {s}
                  </Badge>
                ))}
              </div>
            </div>
          </>
        )}

        {info.serialPorts.length > 0 && (
          <>
            <Separator />
            <div className="space-y-2">
              <p className="text-muted-foreground flex items-center gap-1.5 text-xs font-medium">
                <Cable className="size-3.5" /> Serial / Lidar (
                {info.serialPorts.length})
              </p>
              <div className="flex flex-wrap gap-1.5">
                {info.serialPorts.map((p) => (
                  <Badge
                    key={p}
                    variant="secondary"
                    className="font-mono text-[11px]"
                  >
                    {p.replace("/dev/", "")}
                  </Badge>
                ))}
              </div>
            </div>
          </>
        )}

        {info.usbDevices.length > 0 && (
          <>
            <Separator />
            <div className="space-y-2">
              <p className="text-muted-foreground flex items-center gap-1.5 text-xs font-medium">
                <Usb className="size-3.5" /> USB ({info.usbDevices.length})
              </p>
              <ul className="text-muted-foreground space-y-0.5 text-xs">
                {info.usbDevices
                  .filter((d) => d.product)
                  .map((d) => (
                    <li key={`${d.id}-${d.product}`} className="truncate">
                      <span className="text-foreground">{d.product}</span>{" "}
                      <span className="font-mono">({d.id})</span>
                    </li>
                  ))}
              </ul>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

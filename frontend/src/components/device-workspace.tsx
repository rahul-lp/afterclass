"use client";

import { Smartphone, Tablet } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { AppShell, Brand } from "./app-shell";

const devices = [
  { id: "iphone", name: "iPhone", width: 390, height: 844, Icon: Smartphone },
  { id: "ipad", name: "iPad Air · Portrait", width: 820, height: 1180, Icon: Tablet },
  { id: "ipad-wide", name: "iPad Air · Landscape", width: 1180, height: 820, Icon: Tablet },
] as const;

export function DeviceWorkspace({ children, preview }: { children: ReactNode; preview: boolean }) {
  const [device, setDevice] = useState<(typeof devices)[number]>(devices[2]);
  const [room, setRoom] = useState({ width: 0, height: 0 });
  const stage = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!preview || !stage.current) return;
    const observer = new ResizeObserver(([entry]) => {
      setRoom({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(stage.current);
    return () => observer.disconnect();
  }, [preview]);

  if (!preview) return <AppShell>{children}</AppShell>;
  const scale = room.width && room.height
    ? Math.min(1, room.width / (device.width + 16), room.height / (device.height + 16))
    : 0;

  return <div className="preview-workspace">
    <aside className="device-sidebar">
      <Brand />
      <div className="device-options" role="group" aria-label="Device preview">
        {devices.map(({ id, name, width, height, Icon }, index) => (
          <button key={id} type="button" className="device-option" aria-pressed={device.id === id}
            onClick={() => setDevice(devices[index])}>
            <Icon aria-hidden="true" /><span>{name}<small>{width} × {height}</small></span>
          </button>
        ))}
      </div>
    </aside>
    <div className="preview-stage" ref={stage}>
      <div className="device-fit" style={{ width: (device.width + 16) * scale, height: (device.height + 16) * scale }}>
        <div className="device-frame" data-device={device.id} style={{ transform: `scale(${scale})` }}>
          <div className="device-viewport" style={{ width: device.width, height: device.height }}>
            <AppShell>{children}</AppShell>
          </div>
        </div>
      </div>
    </div>
    <aside id="developer-panel" className="developer-rail" aria-label="Developer inspector">
      <h2>Inspector</h2>
      <p className="inspector-device">{device.name}<br />{device.width} × {device.height} CSS px</p>
      <div id="developer-inspector" />
      <p className="inspector-empty">Open a practice session or voice recall to inspect it.</p>
    </aside>
  </div>;
}

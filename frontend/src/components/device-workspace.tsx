"use client";

import { PanelLeftClose, PanelLeftOpen, PanelRightClose, PanelRightOpen, Smartphone, Tablet } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { AppShell, Brand } from "./app-shell";

const devices = [
  { id: "iphone", name: "iPhone", width: 390, height: 844, Icon: Smartphone },
  { id: "ipad", name: "iPad Air · Portrait", width: 820, height: 1180, Icon: Tablet },
  { id: "ipad-wide", name: "iPad Air · Landscape", width: 1180, height: 820, Icon: Tablet },
] as const;

export function DeviceWorkspace({ children, preview }: { children: ReactNode; preview: boolean }) {
  const [device, setDevice] = useState<(typeof devices)[number]>(devices[0]);
  const [devicesOpen, setDevicesOpen] = useState(true);
  const [inspectorOpen, setInspectorOpen] = useState(true);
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

  return <div className="preview-workspace" data-devices-open={devicesOpen} data-inspector-open={inspectorOpen}>
    <aside className="device-sidebar" aria-label="Device selector">
      <div className="preview-panel-header">
        <div hidden={!devicesOpen}><Brand /></div>
        <button type="button" className="preview-panel-toggle" aria-controls="device-selector"
          aria-expanded={devicesOpen} aria-label={devicesOpen ? "Collapse device selector" : "Expand device selector"}
          onClick={() => setDevicesOpen(!devicesOpen)}>
          {devicesOpen ? <PanelLeftClose aria-hidden="true" /> : <PanelLeftOpen aria-hidden="true" />}
        </button>
      </div>
      <div id="device-selector" hidden={!devicesOpen}>
        <div className="device-options" role="group" aria-label="Device preview">
          {devices.map(({ id, name, width, height, Icon }, index) => (
            <button key={id} type="button" className="device-option" aria-pressed={device.id === id}
              onClick={() => setDevice(devices[index])}>
              <Icon aria-hidden="true" /><span>{name}<small>{width} × {height}</small></span>
            </button>
          ))}
        </div>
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
      <div className="preview-panel-header">
        <h2 hidden={!inspectorOpen}>Inspector</h2>
        <button type="button" className="preview-panel-toggle" aria-controls="inspector-content"
          aria-expanded={inspectorOpen} aria-label={inspectorOpen ? "Collapse Inspector" : "Expand Inspector"}
          onClick={() => setInspectorOpen(!inspectorOpen)}>
          {inspectorOpen ? <PanelRightClose aria-hidden="true" /> : <PanelRightOpen aria-hidden="true" />}
        </button>
      </div>
      <div id="inspector-content" hidden={!inspectorOpen}>
        <p className="inspector-device">{device.name}<br />{device.width} × {device.height} CSS px</p>
        <div id="developer-inspector" />
        <p className="inspector-empty">Open a practice session or voice recall to inspect it.</p>
      </div>
    </aside>
  </div>;
}

import type { Metadata, Viewport } from "next";
import { DeviceWorkspace } from "../components/device-workspace";
import "@zakisheriff/liquid-glass/styles.css";
import "./tokens.css";
import "./globals.css";
import "./workspace.css";
import "./practice.css";

export const metadata: Metadata = {
  title: "AfterClass",
  description: "Revisit your workshops and make what you learned your own.",
};
export const viewport: Viewport = { viewportFit: "cover", themeColor: "#f7f7fa" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-theme="light">
      <body>
        <DeviceWorkspace preview={process.env.AFTERCLASS_DEVICE_PREVIEW === "1" || process.env.NODE_ENV === "development"}>
          {children}
        </DeviceWorkspace>
      </body>
    </html>
  );
}

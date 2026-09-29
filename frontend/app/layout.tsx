import type { Metadata } from "next";

import { NavigationLoaderProvider } from "@/components/NavigationLoader";
import { SiteNav } from "@/components/SiteNav";
import { WarmRoutes } from "@/components/WarmRoutes";

import "./globals.css";

export const metadata: Metadata = {
  title: "Astraea",
  description: "Eyes in the sky for the silence of the sea.",
  icons: {
    icon: "/media/logo.png",
    shortcut: "/media/logo.png",
    apple: "/media/logo.png",
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className="h-full antialiased"
      data-scroll-behavior="smooth"
    >
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="preconnect"
          href="https://fonts.gstatic.com"
          crossOrigin="anonymous"
        />
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link
          href="https://fonts.googleapis.com/css2?family=Lora:wght@400;700&family=Fraunces:wght@400;700&display=swap"
          rel="stylesheet"
        />
        <link
          href="https://api.fontshare.com/v2/css?f[]=satoshi@1&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="min-h-full">
        <NavigationLoaderProvider>
          <SiteNav />
          <WarmRoutes />
          {children}
        </NavigationLoaderProvider>
      </body>
    </html>
  );
}

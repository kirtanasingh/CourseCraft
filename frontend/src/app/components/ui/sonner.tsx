"use client";

import * as React from "react";
import { Toaster as Sonner, type ToasterProps } from "sonner";
import { useTheme } from "../../context/ThemeContext";

let mountedOwnerId: symbol | null = null;
const listeners = new Set<() => void>();

function notifyListeners() {
  listeners.forEach((fn) => fn());
}

/**
 * Global Sonner toaster synced with CourseCraft ThemeContext.
 * Guards against double-mounting if legacy screens still render <Toaster />.
 */
const Toaster = ({ ...props }: ToasterProps) => {
  const { theme, surfaceRaised, text, border } = useTheme();
  const idRef = React.useRef<symbol>(Symbol("toaster"));
  const [isOwner, setIsOwner] = React.useState(false);

  React.useEffect(() => {
    const id = idRef.current;
    const sync = () => {
      if (!mountedOwnerId) {
        mountedOwnerId = id;
      }
      setIsOwner(mountedOwnerId === id);
    };

    sync();
    listeners.add(sync);
    return () => {
      listeners.delete(sync);
      if (mountedOwnerId === id) {
        mountedOwnerId = null;
        notifyListeners();
      }
    };
  }, []);

  if (!isOwner) {
    return null;
  }

  return (
    <Sonner
      theme={theme as ToasterProps["theme"]}
      position="bottom-right"
      richColors
      closeButton
      className="toaster group"
      style={
        {
          "--normal-bg": surfaceRaised,
          "--normal-text": text,
          "--normal-border": border,
        } as React.CSSProperties
      }
      {...props}
    />
  );
};

export { Toaster };

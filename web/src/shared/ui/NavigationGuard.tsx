import { useEffect } from "react";
import { useBlocker } from "react-router";
import { useTranslation } from "react-i18next";
import * as Dialog from "@radix-ui/react-dialog";

export function NavigationGuard({ dirty, onDiscard }: { dirty: boolean; onDiscard?: () => void }) {
  const { t } = useTranslation();
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  return <Dialog.Root open={blocker.state === "blocked"} onOpenChange={(open) => { if (!open && blocker.state === "blocked") blocker.reset(); }}><Dialog.Portal><Dialog.Overlay className="dialog-overlay" /><Dialog.Content className="dialog-content"><Dialog.Title>{t("unsaved")}</Dialog.Title><Dialog.Description>{t("unsavedCopy")}</Dialog.Description><div className="actions"><Dialog.Close asChild><button className="secondary">{t("stay")}</button></Dialog.Close><button className="danger" onClick={() => { onDiscard?.(); if (blocker.state === "blocked") blocker.proceed(); }}>{t("leave")}</button></div></Dialog.Content></Dialog.Portal></Dialog.Root>;
}

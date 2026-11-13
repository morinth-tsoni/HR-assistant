import { useEffect, useState } from "react";
import { useBlocker } from "react-router";
import { useTranslation } from "react-i18next";
import * as Dialog from "@radix-ui/react-dialog";

export function NavigationGuard({ dirty, onDiscard, saving = false, onSave, includeSearch = false }: { dirty: boolean; onDiscard?: () => void; saving?: boolean; onSave?: () => Promise<boolean>; includeSearch?: boolean }) {
  const { t } = useTranslation();
  const [waiting, setWaiting] = useState(false);
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && (currentLocation.pathname !== nextLocation.pathname || includeSearch && currentLocation.search !== nextLocation.search));
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  return <Dialog.Root open={blocker.state === "blocked"} onOpenChange={(open) => { if (!open && blocker.state === "blocked" && !waiting) blocker.reset(); }}><Dialog.Portal><Dialog.Overlay className="dialog-overlay" /><Dialog.Content className="dialog-content"><Dialog.Title>{t("unsaved")}</Dialog.Title><Dialog.Description>{t(saving ? "editorWaitSave" : "unsavedCopy")}</Dialog.Description><div className="actions"><Dialog.Close asChild><button className="secondary" disabled={waiting}>{t("stay")}</button></Dialog.Close>{onSave && <button disabled={waiting} onClick={async () => { setWaiting(true); try { if (await onSave() && blocker.state === "blocked") blocker.proceed(); } finally { setWaiting(false); } }}>{t("editorSaveLeave")}</button>}<button className="danger" disabled={saving || waiting} onClick={() => { onDiscard?.(); if (blocker.state === "blocked") blocker.proceed(); }}>{t("leave")}</button></div></Dialog.Content></Dialog.Portal></Dialog.Root>;
}

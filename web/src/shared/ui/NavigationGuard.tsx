import { useEffect, useState } from "react";
import { useBlocker } from "react-router";
import { useTranslation } from "react-i18next";
import * as Dialog from "@radix-ui/react-dialog";

export function NavigationGuard({ dirty, onDiscard, saving = false, onSave, includeSearch = false, ignoreSearchParams = [] }: { dirty: boolean; onDiscard?: () => void; saving?: boolean; onSave?: () => Promise<boolean>; includeSearch?: boolean; ignoreSearchParams?: string[] }) {
  const { t } = useTranslation();
  const [waiting, setWaiting] = useState(false);
  const normalized = (search: string) => { const params = new URLSearchParams(search); ignoreSearchParams.forEach((key) => params.delete(key)); params.sort(); return params.toString(); };
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && (currentLocation.pathname !== nextLocation.pathname || includeSearch && normalized(currentLocation.search) !== normalized(nextLocation.search)));
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  return <Dialog.Root open={blocker.state === "blocked"} onOpenChange={(open) => { if (!open && blocker.state === "blocked" && !waiting) blocker.reset(); }}><Dialog.Portal><Dialog.Overlay className="dialog-overlay" /><Dialog.Content className="dialog-content"><Dialog.Title>{t("unsaved")}</Dialog.Title><Dialog.Description>{t(saving ? "editorWaitSave" : "unsavedCopy")}</Dialog.Description><div className="actions"><Dialog.Close asChild><button className="secondary" disabled={waiting}>{t("stay")}</button></Dialog.Close>{onSave && <button disabled={waiting} onClick={async () => { setWaiting(true); try { if (await onSave() && blocker.state === "blocked") blocker.proceed(); } finally { setWaiting(false); } }}>{t("editorSaveLeave")}</button>}<button className="danger" disabled={saving || waiting} onClick={() => { onDiscard?.(); if (blocker.state === "blocked") blocker.proceed(); }}>{t("leave")}</button></div></Dialog.Content></Dialog.Portal></Dialog.Root>;
}

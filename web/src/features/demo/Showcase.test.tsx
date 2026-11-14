import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { SessionProvider } from "../../app/session";
import i18n from "../../app/i18n";
import Showcase from "./Showcase";
import type { ShowcaseData } from "./Showcase";
const story:ShowcaseData={installed:true,version:1,anchor_date:"2026-11-14",company_ru:"Керуен Лаб — вымышленная компания",company_kk:"Керуен Лаб — ойдан шығарылған компания",context_headcount:72,routes:{adaptation:"/cases/alia",pulse:"/surveys/wave/overview#series-history",exit:"/surveys/exit/results",effect:"/actions/effect",pending_effect:"/actions/pending",early_response:"/surveys/month/responses/alia"},public_form:"/s/fictional"};
let demo:boolean,installed:ShowcaseData,failed:boolean;
const fetchMock=vi.fn(async(input:RequestInfo|URL)=>{const path=String(input);const data=path==="/api/auth/me"?{user:{id:"hr",email:"hr@example.test",is_admin:true},csrf_token:"csrf",demo_mode:demo}:failed?{detail:"Unavailable"}:installed;return {ok:path==="/api/auth/me"||!failed,status:path!=="/api/auth/me"&&failed?400:200,json:async()=>structuredClone(data)} as Response;});
function open(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={client}><SessionProvider><MemoryRouter><Showcase/></MemoryRouter></SessionProvider></QueryClientProvider>);return client;}
beforeEach(async()=>{demo=true;installed=story;failed=false;fetchMock.mockClear();vi.stubGlobal("fetch",fetchMock);await i18n.changeLanguage("ru");});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it("does not load fictional story for a standard instance",async()=>{demo=false;open();await waitFor(()=>expect(fetchMock).toHaveBeenCalledTimes(1));expect(fetchMock.mock.calls[0][0]).toBe("/api/auth/me");expect(screen.queryByRole("region")).toBeNull();});
it("shows scenario paths and manual limitations without claiming headcount as responses",async()=>{open();await screen.findByRole("heading",{name:story.company_ru});expect(screen.getByRole("link",{name:/Продолжить адаптацию/}).getAttribute("href")).toBe(story.routes.adaptation);expect(screen.getByRole("link",{name:/Пройти демонстрационный/}).getAttribute("target")).toBe("_blank");expect(screen.getByText(/не число участников опросов/)).toBeTruthy();fireEvent.click(screen.getByText("Сценарий встречи с HR"));expect(screen.getByText(/Разборы истории подготовлены вручную/)).toBeTruthy();await act(()=>i18n.changeLanguage("kk"));expect(screen.getByRole("heading",{name:story.company_kk})).toBeTruthy();expect(screen.getByText(/2026-11-14 UTC/)).toBeTruthy();});
it("keeps uninstalled state empty and explains a closed public collection",async()=>{installed={installed:false};const client=open();await waitFor(()=>expect(fetchMock).toHaveBeenCalledTimes(2));expect(screen.queryByRole("region")).toBeNull();cleanup();client.clear();installed={...story,public_form:null};open();await screen.findByRole("heading",{name:story.company_ru});expect(screen.queryByRole("link",{name:/Пройти демонстрационный/})).toBeNull();expect(screen.getByText(/Демонстрационный сбор закрыт/)).toBeTruthy();});
it("retries an independent story error",async()=>{failed=true;open();const retry=await screen.findByRole("button",{name:"Попробовать снова"});failed=false;fireEvent.click(retry);expect(await screen.findByRole("heading",{name:story.company_ru})).toBeTruthy();});

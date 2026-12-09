/**
 * The double has to answer for the core it stands in for.
 *
 * Screen tests run the real `core.ts` against `installFakeCore`, so a command
 * the double has no case for fails only when some test happens to press the
 * button that sends it, and an option whose arguments drifted from the
 * function it answers for keeps compiling against a call the shell no longer
 * makes. tsc holds every option to its core function; the run below sends
 * every export through the real transport and holds the double to each
 * command it sees.
 */

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { invoke } from "@tauri-apps/api/core";
import { describe, expect, it } from "vitest";

import * as core from "./core";
import { CONVERSATION_KEY, installFakeCore, type FakeCoreOptions } from "./test/fakeCore";

const FAKE_CORE = join(dirname(fileURLToPath(import.meta.url)), "test", "fakeCore.ts");

type Call = (...args: never[]) => Promise<unknown>;
type Answer<F extends Call> = Awaited<ReturnType<F>>;
/** Answers for one function: its arguments with defaults filled in, and its answer. */
type Mirror<F extends Call> = (...args: Required<Parameters<F>>) => Answer<F>;
/** The source owner is WebView metadata and never reaches the fake IPC. */
type MirrorWithoutSourceOwner<F extends Call> = Required<Parameters<F>> extends [...infer Args, symbol]
  ? (...args: Args) => Answer<F> : never;
/** As `Mirror`, then handed the state the double holds. */
type Transition<F extends Call> = (...args: [...Required<Parameters<F>>, current: Answer<F>]) => Answer<F>;
/** Shared by commands that differ only in format, which comes first; each command must fit. */
type ByFormat<F extends Call> = F extends Call ? (format: string, ...args: Required<Parameters<F>>) => Answer<F> : never;
type AssistanceWrite =
  | typeof core.createAssistanceGoal | typeof core.editAssistanceGoal | typeof core.linkAssistanceObservation
  | typeof core.refreshAssistanceObservation | typeof core.bindAssistanceGoalSource | typeof core.actAssistanceItem;

/** Each function-valued option, as the core function it answers for says it should look. */
type Hooks = {
  startingDraft: Mirror<typeof core.startDraft>;
  readingDraftOperation: Mirror<typeof core.draftOperation>;
  readingDraftResult: Mirror<typeof core.draftOperationResult>;
  cancellingDraftOperation: Mirror<typeof core.cancelDraftOperation>;
  librarySources: Mirror<typeof core.librarySources>;
  libraryItems: Mirror<typeof core.libraryItems>;
  libraryItem: Mirror<typeof core.libraryItem>;
  searchLibrary: Mirror<typeof core.searchLibrary>;
  drafting: Mirror<typeof core.draftReply>;
  authorizing: Mirror<typeof core.authorizeDirectory>;
  planning: Mirror<typeof core.previewPlan>;
  graphing: Mirror<typeof core.peopleGraph>;
  evidenceSources: Mirror<typeof core.evidenceSources>;
  readingEvidenceEvent: Mirror<typeof core.readEvidenceEvent>;
  correctingTie: Mirror<typeof core.correctTie>;
  summarizing: Mirror<typeof core.personSummary>;
  preparing: Mirror<typeof core.prepareDraft>;
  listingConversations: Mirror<typeof core.listConversations>;
  readingConversationTimeline: Mirror<typeof core.conversationTimeline>;
  selectingConversation: MirrorWithoutSourceOwner<typeof core.selectConversationSegment>;
  preparingConversation: Mirror<typeof core.prepareConversationDraft>;
  draftingConversation: Mirror<typeof core.draftConversationReply>;
  generating: Mirror<typeof core.generateDraft>;
  discardingDraft: MirrorWithoutSourceOwner<typeof core.discardDraft>;
  readingScopedRegisterStatus: Mirror<typeof core.scopedRegisterStatus>;
  scopedDrafting: Mirror<typeof core.draftScopedReply>;
  proposingScopedRegister: Mirror<typeof core.proposeScopedRegister>;
  confirmingScopedRegister: Mirror<typeof core.confirmScopedRegister>;
  discardingScopedRegister: Mirror<typeof core.discardScopedRegisterProposal>;
  readingImport: ByFormat<typeof core.previewSoulImportV1 | typeof core.previewTelegram>;
  importing: ByFormat<typeof core.commitSoulImportV1 | typeof core.commitTelegram>;
  listingImportNamespaces: Mirror<typeof core.listImportNamespaces>;
  preparingImport: Mirror<typeof core.prepareImport>;
  confirmingImport: Mirror<typeof core.confirmImport>;
  discardingImport: Mirror<typeof core.discardImport>;
  lookingUpImport: Mirror<typeof core.importOperation>;
  recentImports: Mirror<typeof core.recentImportOperations>;
  recoveringImport: Mirror<typeof core.importRecoveryState>;
  preparingMemory: Mirror<typeof core.prepareMemoryContext>;
  preparingTask: Mirror<typeof core.prepareTaskContext>;
  draftingMemory: Mirror<typeof core.draftReplyWithMemory>;
  preparingDraftMemory: Mirror<typeof core.prepareDraftWithMemory>;
  preparingInsight: Mirror<typeof core.prepareInsightContext>;
  draftingInsight: Mirror<typeof core.localDraftWithInsight>;
  preparingDraftInsight: Mirror<typeof core.prepareDraftWithInsight>;
  readingInsights: Mirror<typeof core.localInsights>;
  ignoringInsight: Mirror<typeof core.ignoreLocalInsight>;
  recomputingInsight: Mirror<typeof core.recomputeLocalInsight>;
  readingAssistanceItems: Mirror<typeof core.assistanceItems>;
  readingAssistanceItem: Mirror<typeof core.assistanceItem>;
  /** Six writes share it, so the request it is handed stays untyped. */
  changingAssistance: (command: string, request: Record<string, unknown>) => Answer<AssistanceWrite>;
  preparingAssistance: Mirror<typeof core.prepareAssistanceContext>;
  assistanceWorkStatus: Mirror<typeof core.assistanceWorkStatus>;
  readingAssistanceWork: Mirror<typeof core.assistanceItemWork>;
  retryingAssistanceWork: Mirror<typeof core.retryAssistanceWork>;
  readingAssistanceReminder: Mirror<typeof core.assistanceReminder>;
  settingAssistanceReminder: Mirror<typeof core.setAssistanceReminder>;
  readingAssistanceFeedback: Mirror<typeof core.assistanceFeedback>;
  settingAssistanceFeedback: Mirror<typeof core.setAssistanceFeedback>;
  readingAssistanceCategories: Mirror<typeof core.assistanceCategoryPreferences>;
  settingAssistanceCategory: Mirror<typeof core.setAssistanceCategoryPreference>;
  withdrawingAssistanceNotification: Mirror<typeof core.retryAssistanceNotificationWithdrawal>;
  notificationRuntimeStatus: Mirror<typeof core.assistanceNotificationRuntimeStatus>;
  readingAssistanceLocalPreparation: Mirror<typeof core.assistanceLocalPreparation>;
  settingAssistanceLocalPreparation: Mirror<typeof core.setAssistanceLocalPreparation>;
  previewingAssistanceLocalTemplate: Mirror<typeof core.previewAssistanceLocalTemplate>;
  recording: Mirror<typeof core.answerQuestionnaire>;
  profile: Mirror<typeof core.profileScreen>;
  correcting: Mirror<typeof core.correctAxis>;
  voicing: Mirror<typeof core.setVoice>;
  memories: Mirror<typeof core.memoryList>;
  opening: Mirror<typeof core.memoryDetail>;
  writing: Mirror<typeof core.createMemory>;
  editing: Mirror<typeof core.updateMemory>;
  pricing: Mirror<typeof core.previewForget>;
  forgetting: Mirror<typeof core.forgetMemory>;
  research: Mirror<typeof core.researchPreview>;
  audit: Mirror<typeof core.auditChain>;
  rereading: Transition<typeof core.collectStatus>;
  granting: Transition<typeof core.grantCollectConsent>;
  revoking: Transition<typeof core.revokeCollectConsent>;
  endpointing: Transition<typeof core.setUserEndpoint>;
};

/** Each value option, as the answer of the core function it stands for. */
type Values = {
  snapshot: Answer<typeof core.configSnapshot>;
  status: Answer<typeof core.sessionStatus>;
  files: Answer<typeof core.filesView>;
  graph: Answer<typeof core.peopleGraph>;
  scopedRecipients: Answer<typeof core.scopedRegisterRecipients>;
  importNamespaces: Answer<typeof core.listImportNamespaces>;
  importOperations: Answer<typeof core.recentImportOperations>;
  insights: Answer<typeof core.localInsights>;
  assistanceRows: Answer<typeof core.assistanceItems>["items"];
  questions: Answer<typeof core.questionnaire>;
  collect: Answer<typeof core.collectStatus>;
};

type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;
type FitsOne<Actual, Wanted> = [Actual] extends [(...args: infer Q) => infer S]
  ? [Wanted] extends [(...args: infer P) => infer R]
    ? Same<Required<Q>, Required<P>> extends true ? Same<Awaited<S>, Awaited<R>> : false
    : false
  : false;
type Fits<Actual, Wanted> = [Actual] extends [never] ? false : [Wanted] extends [never] ? false
  : false extends (Wanted extends unknown ? FitsOne<Actual, Wanted> : never) ? false : true;
type Option<K> = K extends keyof FakeCoreOptions ? NonNullable<FakeCoreOptions[K]> : never;
type Drifted =
  | { [K in keyof Hooks]: Fits<Option<K>, Hooks[K]> extends true ? never : K }[keyof Hooks]
  | { [K in keyof Values]: [Option<K>] extends [never] ? K : Same<Option<K>, Values[K]> extends true ? never : K }[keyof Values]
  | Exclude<keyof FakeCoreOptions, keyof Hooks | keyof Values>;

/** tsc fails on this line, naming every option that no longer matches its core function. */
const drifted: [Drifted] extends [never] ? "none" : Drifted = "none";

/** Exports that never reach the IPC, so the double has nothing to answer for them. */
const LOCAL_ONLY = {
  getDraftSourceRevision: "returns this WebView's draft-source symbol",
  getExternalSourceRevision: "returns this WebView's runtime-change symbol",
  getRuntimeSyncFailure: "returns the sync notice this module last set",
  hasPendingSourceChanges: "reads this module's pending-write and runtime counters",
  subscribeDraftSource: "adds a listener to this module's draft-source fan-out",
  subscribeExternalSource: "adds a listener to this module's runtime-change fan-out",
} as const satisfies { readonly [K in keyof typeof core]?: string };

/**
 * Exports whose command the double leaves unanswered on purpose. A screen
 * test that reaches one through `installFakeCore` fails in the double's
 * default branch, which is the moment to give it a case and drop it here.
 */
const NOT_FAKED = {
  cancelResearchSave: "ResearchSave.test.tsx spies core.ts; core.researchSave.test.ts mocks invoke",
  confirmResearchSave: "ResearchSave.test.tsx spies core.ts; core.researchSave.test.ts mocks invoke",
  prepareResearchSave: "ResearchSave.test.tsx spies core.ts; core.researchSave.test.ts mocks invoke",
  prepareSyntheticImport: "the loopback API's built-in fixture; no screen sends it",
  retryForgetCleanup: "Memory.outcome.test.tsx mocks core.ts for the cleanup retry",
  runtimeMemory: "shared-runtime read typed by generated/runtime.ts; no screen sends it",
  runtimePeople: "shared-runtime read typed by generated/runtime.ts; no screen sends it",
  runtimeStatus: "shared-runtime read typed by generated/runtime.ts; no screen sends it",
} as const satisfies { readonly [K in keyof typeof core]?: string };

type Exports = typeof core;
/** For the exports that read their argument before sending; every other export is called bare. */
const ARGS: { readonly [K in keyof Exports]?: Exports[K] extends (...args: infer P) => unknown ? P : never } = {
  conversationTimeline: [{ conversation: CONVERSATION_KEY }],
  prepareResearchSave: [{ scope: { from_day: "2026-01-01", to_day: "2026-01-02" }, destination: "synthetic.zip" }],
  prepareTaskContext: [{ candidate_ids: [], task: "synthetic task" }],
  selectConversationSegment: [{ conversation: CONVERSATION_KEY, target_event_id: "synthetic-event" }],
  startDraft: [{ operation_id: "synthetic-operation", approval: { preparation_id: "synthetic-preparation", plan_hash: "synthetic-hash" } }],
  subscribeDraftSource: [() => undefined],
  subscribeExternalSource: [() => undefined],
};

/** Every exported function, called once against the double, and the commands each one sent. */
async function sweep(): Promise<ReadonlyMap<string, readonly string[]>> {
  const fake = installFakeCore();
  const sent = new Map<string, readonly string[]>();
  for (const [name, value] of Object.entries(core) as [string, unknown][]) {
    if (typeof value !== "function" || value.prototype instanceof Error) continue;
    const before = fake.calls.length;
    let returned: unknown;
    try {
      returned = value(...((ARGS as Partial<Record<string, readonly unknown[]>>)[name] ?? []));
    } catch {
      // Refused before sending anything, which the empty list below records.
    }
    if (returned instanceof Promise) await returned.catch(() => undefined);
    // A subscription's first read goes out once its listener is registered.
    await new Promise<void>((resolve) => { window.setTimeout(resolve, 0); });
    if (typeof returned === "function") returned();
    sent.set(name, fake.calls.slice(before).map((call) => call.cmd));
  }
  return sent;
}

/** Whether the double has a case for `command`, rather than its refusal of one it lacks. */
function answered(command: string): Promise<boolean> {
  return invoke(command, {}).then(
    () => true,
    (reason: unknown) => reason !== `the shell called a command the core does not have: ${command}`,
  );
}

describe("替身和 core.ts 对得上", () => {
  it("每个替身选项的参数和回答都与它代答的 core.ts 函数一致", () => {
    expect(drifted).toBe("none");
  });

  it("core.ts 每个导出函数发出的命令替身都回答，例外都写明原因", async () => {
    const sent = await sweep();
    const silent = [...sent].filter(([, commands]) => commands.length === 0).map(([name]) => name);
    expect(silent.sort()).toEqual(Object.keys(LOCAL_ONLY).sort());
    expect([...new Set([...sent.values()].flat())].sort()).toEqual(Object.values(core.COMMANDS).sort());

    expect(await answered("no_such_command")).toBe(false);
    const unanswered = new Set<string>();
    for (const [name, commands] of sent) {
      for (const command of commands) if (!(await answered(command))) unanswered.add(name);
    }
    expect([...unanswered].sort()).toEqual(Object.keys(NOT_FAKED).sort());
  });

  it("替身回答的每条命令都在 core.ts 的命令表里", async () => {
    installFakeCore();
    const source = readFileSync(FAKE_CORE, "utf8");
    const start = source.indexOf("mockIPC(");
    const end = source.indexOf("shouldMockEvents", start);
    expect(start, "fakeCore.ts answers through one mockIPC handler").toBeGreaterThan(-1);
    expect(end).toBeGreaterThan(start);
    const cases = [...source.slice(start, end).matchAll(/^\s*case "([^"]+)":/gm)].map((match) => match[1] ?? "");
    expect(cases.length).toBeGreaterThan(0);
    const commands = new Set<string>(Object.values(core.COMMANDS));
    expect(cases.filter((command) => !commands.has(command))).toEqual([]);
    for (const command of cases) expect(await answered(command), command).toBe(true);
  });
});

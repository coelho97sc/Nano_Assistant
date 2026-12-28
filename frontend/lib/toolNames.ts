/**
 * What an action is called in the chat: "A ver o espaço em disco…", never
 * "pc_storage_info".
 *
 * One table for the chat and the NANO island: electron/lib/tool-labels.json,
 * read here at build time the same way version.json is. Each entry is the
 * Portuguese infinitive, the English imperative and the English -ing form;
 * the Portuguese "A …" sentence comes from the infinitive.
 * tests/test_tool_labels.py fails when a tool has no entry.
 */
import LABELS from "../../electron/lib/tool-labels.json";
import { locale, t } from "./i18n";

const TABLE = LABELS as unknown as Record<string, [string, string, string]>;

function entry(name: string): [string, string, string] | undefined {
  return Object.prototype.hasOwnProperty.call(TABLE, name) ? TABLE[name] : undefined;
}

/** A tool this table does not know (a third-party plugin) stays readable. */
const readable = (name: string) => name.replace(/[._]+/g, " ").trim();

const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

/** The action, for its card once the step is over. */
export function toolName(name: string): string {
  const known = entry(name);
  if (!known) return readable(name);
  return locale() === "en" ? known[1] : known[0];
}

/** Actions slow enough that the wait needs explaining. */
const SLOW: Record<string, () => string> = {
  deep_research: () => t("A investigar a fundo: várias pesquisas e sítios…"),
};

/** The same action while it is happening. */
export function toolRunning(name: string): string {
  if (Object.prototype.hasOwnProperty.call(SLOW, name)) return SLOW[name]();
  const known = entry(name);
  if (locale() === "en") return `${known ? known[2] : `Running ${readable(name)}`}…`;
  return `A ${known ? lowerFirst(known[0]) : `executar ${readable(name)}`}…`;
}

/** Swaps any known tool id inside a sentence (a plan's step) for its name. */
export function nameToolsIn(text: string): string {
  return text.replace(/\b[a-z]+(?:[._][a-z]+)+\b/g, (id) => (entry(id) ? toolName(id) : id));
}

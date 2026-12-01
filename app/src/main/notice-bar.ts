/**
 * Draws the notice store (lib/notices.ts) into the main window (v0.5 WP1b).
 *
 * Role: the only DOM code for notices. The store decides what exists; this
 * draws three places from it:
 * - the notice bar above the scrolling content (errors and confirmations,
 *   filtered by page and by "subtitles running", `barNotices`);
 * - a dot on the 「模型」 navigation item counting the suggestions for that page;
 * - the models page's suggestion card.
 * Elements are kept per notice id and patched in place, so a progress update
 * does not move focus or collapse an opened 「詳細資料」. Focus that was inside a
 * notice when it disappeared goes to the next notice or the page heading
 * (X-12). Pointer or focus inside a notice pauses its auto-dismiss. After a
 * language switch, `redraw()` translates every text again (X-04).
 */

import { h, replace, setAttributeIfChanged, setIfChanged } from "../lib/dom";
import { tp } from "../lib/i18n";
import {
  barNotices,
  focusAfterRemoval,
  noticeView,
  suggestionsFor,
  type Notice,
  type NoticeContext,
  type NoticeStore,
  type NoticeView,
} from "../lib/notices";
import type { NotesBlock } from "../lib/update-notes";

export interface NoticeBarDom {
  /** The bar (`#notices`, the polite live region). */
  readonly bar: HTMLElement;
  /** Navigation items by page, for the suggestion dot. */
  readonly navItem: (page: string) => HTMLElement | null;
  /** Where a page shows its suggestions (the models page card), or null. */
  readonly card: (page: string) => HTMLElement | null;
  /** The heading of the page on screen (h1 with tabindex=-1), focus's last resort. */
  readonly heading: () => HTMLElement | null;
  /** The close button's label and accessible name, in the current language. */
  readonly closeText: () => { readonly label: string; readonly aria: string };
  /** The 「詳細資料」 summary in the current language. */
  readonly detailsText: () => string;
}

interface Drawn {
  readonly root: HTMLElement;
  readonly text: HTMLElement;
  readonly body: HTMLElement;
  readonly actions: HTMLElement;
  details: { readonly root: HTMLDetailsElement; readonly summary: HTMLElement; readonly text: HTMLElement } | null;
  notes: { readonly root: HTMLDetailsElement; readonly summary: HTMLElement } | null;
  notesBlocks: readonly NotesBlock[] | null;
  /** The action ids the buttons were built for; null until the first draw (a notice may have no actions). */
  actionIds: string | null;
}

function notesBody(blocks: readonly NotesBlock[]): HTMLElement {
  // Text nodes only: the notes come from the network (lib/update-notes.ts).
  const render = (b: NotesBlock): HTMLElement =>
    b.kind === "heading"
      ? h("p", { class: "update-notes-heading" }, b.text)
      : b.kind === "list"
        ? h("ul", {}, ...b.items.map((item) => h("li", {}, item)))
        : h("p", {}, b.text);
  return h("div", { class: "update-notes-body", tabindex: 0 }, ...blocks.map(render));
}

export class NoticeBar {
  private readonly bar = new Map<string, Drawn>();
  private readonly cards = new Map<string, Drawn>();
  /** Ids in the bar's order at the last render (focusAfterRemoval needs the order before a removal). */
  private shownIds: string[] = [];
  /**
   * A notice that held focus was replaced by one with the same key (e.g. the
   * update offer by its download progress after 「安裝」): the replacement takes
   * the focus once it is drawn.
   */
  private focusReplacement: string | null = null;

  constructor(
    private readonly store: NoticeStore,
    private readonly dom: NoticeBarDom,
    private readonly context: () => NoticeContext,
  ) {
    store.subscribe((change) => {
      if (change.type !== "removed") {
        this.render();
        if (change.type === "added" && this.focusReplacement !== null) {
          const key = this.focusReplacement;
          this.focusReplacement = null;
          if (change.notice.key === key) this.focusNotice(change.notice.id);
        }
        return;
      }
      const id = change.notice.id;
      const drawn = this.bar.get(id) ?? this.cards.get(id);
      const hadFocus = drawn !== undefined && drawn.root.contains(document.activeElement);
      const before = this.shownIds;
      this.render();
      if (!hadFocus) return;
      // The store adds the replacement right after this event (NoticeStore.add).
      if (change.reason === "replaced" && change.notice.key !== undefined) {
        this.focusReplacement = change.notice.key;
        this.dom.heading()?.focus();
        return;
      }
      this.moveFocusAfter(before, id);
    });
  }

  /** Draws the bar, the dots and the cards for the current page and session state. */
  render(): void {
    const ctx = this.context();
    const all = this.store.list();
    const shown = barNotices(all, ctx);
    this.shownIds = shown.map((n) => n.id);
    this.sync(this.dom.bar, this.bar, shown);
    this.renderSuggestions(all);
  }

  /**
   * The interface language changed: every text again (X-04). Every render
   * resolves the texts afresh (`noticeView`), so this is a full render.
   */
  redraw(): void {
    this.render();
  }

  private renderSuggestions(all: readonly Notice[]): void {
    const pages = new Set(["transcript", "models", "settings"]);
    for (const n of all) if (n.kind === "suggestion" && n.targetPage) pages.add(n.targetPage);
    for (const page of pages) {
      const suggestions = suggestionsFor(all, page);
      const nav = this.dom.navItem(page);
      if (nav) this.drawDot(nav, suggestions.length);
      const card = this.dom.card(page);
      if (card) {
        card.hidden = suggestions.length === 0;
        const list = card.querySelector<HTMLElement>(".suggestion-list") ?? card;
        this.sync(list, this.cards, suggestions, page);
      }
    }
  }

  private drawDot(nav: HTMLElement, count: number): void {
    let dot = nav.querySelector<HTMLElement>(".nav-dot");
    if (count === 0) {
      dot?.remove();
      return;
    }
    if (!dot) {
      // role=img with a label: the button's name becomes 「模型 1 則建議」, not a bare 「模型」 plus a dot.
      dot = h("span", { class: "nav-dot", role: "img" });
      nav.appendChild(dot);
    }
    setAttributeIfChanged(dot, "aria-label", tp("nav.suggestions", count, { count }));
    setIfChanged(dot, "textContent", String(count));
  }

  /** Puts exactly `notices` (newest first) into `container`, reusing their elements. */
  private sync(container: HTMLElement, drawn: Map<string, Drawn>, notices: readonly Notice[], page?: string): void {
    const keep = new Set(notices.map((n) => n.id));
    for (const [id, d] of drawn) {
      // Cards of other pages are not in this container; leave them alone.
      if (page !== undefined && d.root.dataset.page !== page) continue;
      if (!keep.has(id)) {
        // Hidden by a filter (page change, subtitles started) while it held focus: do not leave focus on <body>.
        const hadFocus = d.root.contains(document.activeElement);
        d.root.remove();
        if (hadFocus) this.dom.heading()?.focus();
        drawn.delete(id);
      }
    }
    let previous: HTMLElement | null = null;
    for (const notice of notices) {
      let d = drawn.get(notice.id);
      if (!d) {
        d = this.create(notice);
        if (page !== undefined) d.root.dataset.page = page;
        drawn.set(notice.id, d);
      }
      this.patch(d, noticeView(notice));
      const expected: ChildNode | null = previous ? previous.nextSibling : container.firstChild;
      if (expected !== d.root) container.insertBefore(d.root, expected);
      previous = d.root;
    }
  }

  private create(notice: Notice): Drawn {
    const text = h("p", { class: "notice-text" });
    const body = h("div", { class: "notice-body" }, text);
    const actions = h("div", { class: "notice-actions" });
    const root = h("div", { class: "notice", "data-kind": notice.kind, "data-id": notice.id }, body, actions);
    if (notice.key) root.dataset.key = notice.key;
    // Reading it pauses the auto-dismiss (lib/notices.ts hold/release).
    const id = notice.id;
    root.addEventListener("pointerenter", () => this.store.hold(id));
    root.addEventListener("pointerleave", () => {
      if (!root.contains(document.activeElement)) this.store.release(id);
    });
    root.addEventListener("focusin", () => this.store.hold(id));
    root.addEventListener("focusout", (e) => {
      const next = e.relatedTarget;
      if (next instanceof Node && root.contains(next)) return;
      if (root.matches(":hover")) return;
      this.store.release(id);
    });
    return { root, text, body, actions, details: null, notes: null, notesBlocks: null, actionIds: null };
  }

  private patch(d: Drawn, view: NoticeView): void {
    setIfChanged(d.root.dataset, "kind", view.kind);
    // Errors interrupt (role=alert); the rest is read by the bar's polite live region (X-10).
    if (view.role) setAttributeIfChanged(d.root, "role", view.role);
    else d.root.removeAttribute("role");
    setIfChanged(d.text, "textContent", view.text);

    if (view.details !== null) {
      if (!d.details) {
        const summary = h("summary");
        const text = h("p", { class: "notice-details-text" });
        d.details = { root: h("details", { class: "notice-details" }, summary, text), summary, text };
        d.body.appendChild(d.details.root);
      }
      setIfChanged(d.details.summary, "textContent", this.dom.detailsText());
      setIfChanged(d.details.text, "textContent", view.details);
    } else if (d.details) {
      d.details.root.remove();
      d.details = null;
    }

    if (view.notes) {
      if (!d.notes || d.notesBlocks !== view.notes.blocks) {
        d.notes?.root.remove();
        const summary = h("summary");
        d.notes = { root: h("details", { class: "update-notes" }, summary, notesBody(view.notes.blocks)), summary };
        d.notesBlocks = view.notes.blocks;
        d.body.appendChild(d.notes.root);
      }
      setIfChanged(d.notes.summary, "textContent", view.notes.summary);
    } else if (d.notes) {
      d.notes.root.remove();
      d.notes = null;
      d.notesBlocks = null;
    }

    const ids = view.actions.map((a) => a.id).join("\n");
    if (ids !== d.actionIds) {
      d.actionIds = ids;
      const id = view.id;
      const buttons = view.actions.map((a) => {
        const b = h("button", { type: "button", class: "ghost", "data-action": a.id }, a.label);
        b.addEventListener("click", () => this.store.get(id)?.actions?.find((x) => x.id === a.id)?.run());
        return b;
      });
      const close = h("button", { type: "button", class: "ghost notice-close", "data-action": "close" });
      close.addEventListener("click", () => this.store.close(id));
      replace(d.actions, ...buttons, close);
    }
    for (const a of view.actions) {
      const b = d.actions.querySelector<HTMLButtonElement>(`button[data-action="${CSS.escape(a.id)}"]`);
      if (b) setIfChanged(b, "textContent", a.label);
    }
    const close = d.actions.querySelector<HTMLButtonElement>("button.notice-close");
    if (close) {
      const text = this.dom.closeText();
      setIfChanged(close, "textContent", text.label);
      setAttributeIfChanged(close, "aria-label", text.aria);
    }
  }

  /** X-12: focus was in the notice that went away. */
  private moveFocusAfter(shownBefore: readonly string[], removedId: string): void {
    const target = focusAfterRemoval(
      shownBefore.filter((id) => id === removedId || this.bar.has(id)),
      removedId,
    );
    if (target.kind === "notice" && this.focusNotice(target.id)) return;
    this.dom.heading()?.focus();
  }

  /** Focuses a drawn notice's first button; false when it is not on screen. */
  private focusNotice(id: string): boolean {
    const button = (this.bar.get(id) ?? this.cards.get(id))?.root.querySelector<HTMLElement>("button");
    if (!button) return false;
    button.focus();
    return true;
  }
}

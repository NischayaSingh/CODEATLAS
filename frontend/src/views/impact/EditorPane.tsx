import React from "react";
import { editorFont, editorTheme, followTheme, monaco } from "../../lib/editor";
import type { OpenFile } from "../../lib/drafts";

export type Reveal = {
  path: string;
  line: number;
  /** The line is one of the original, which the draft may not have any more. */
  old?: boolean;
  count: number;
};
export type EditorHandle = { undo: () => void; redo: () => void };

/** The draft of one file, on its own or beside the original. */
export default React.forwardRef<
  EditorHandle,
  {
    file?: OpenFile;
    compare: boolean;
    reveal?: Reveal;
    /** Lines to mark, such as the call that no longer fits. */
    marks: { line: number; text: string; tone: "danger" | "warning" }[];
  }
>(function EditorPane({ file, compare, reveal, marks }, handle) {
  const plainHost = React.useRef<HTMLDivElement>(null);
  const diffHost = React.useRef<HTMLDivElement>(null);
  const plain = React.useRef<monaco.editor.IStandaloneCodeEditor>();
  const diff = React.useRef<monaco.editor.IStandaloneDiffEditor>();
  const shown = React.useRef<OpenFile>();
  const flash = React.useRef<monaco.editor.IEditorDecorationsCollection[]>([]);
  React.useEffect(() => {
    const common = {
      automaticLayout: true,
      minimap: { enabled: false },
      // At its first or last line the page scrolls on, to the results below.
      scrollbar: { alwaysConsumeMouseWheel: false },
      theme: editorTheme(),
      scrollBeyondLastLine: false,
      ...editorFont,
    };
    plain.current = monaco.editor.create(plainHost.current!, {
      ...common,
      ariaLabel: "Draft of the file",
      glyphMargin: false,
    });
    diff.current = monaco.editor.createDiffEditor(diffHost.current!, {
      ...common,
      originalEditable: false,
      renderSideBySide: true,
      // Side by side also where there is little room: that is what was asked for.
      useInlineViewWhenSpaceIsLimited: false,
      renderOverviewRuler: false,
      renderIndicators: false,
      renderMarginRevertIcon: false,
    });
    const unfollow = followTheme();
    return () => {
      unfollow();
      if (shown.current && plain.current?.getModel())
        shown.current.view = plain.current.saveViewState();
      plain.current?.dispose();
      diff.current?.dispose();
      shown.current = undefined;
    };
  }, []);
  React.useEffect(() => {
    const ed = plain.current!;
    if (shown.current && shown.current !== file && ed.getModel())
      shown.current.view = ed.saveViewState();
    shown.current = file;
    ed.setModel(file?.model ?? null);
    if (file?.view) ed.restoreViewState(file.view);
    diff.current!.setModel(
      file && compare
        ? { original: file.original, modified: file.model }
        : null,
    );
  }, [file, compare]);
  const active = () =>
    compare ? diff.current?.getModifiedEditor() : plain.current;
  React.useImperativeHandle(handle, () => ({
    undo: () => {
      active()?.focus();
      active()?.trigger("toolbar", "undo", null);
    },
    redo: () => {
      active()?.focus();
      active()?.trigger("toolbar", "redo", null);
    },
  }));
  React.useEffect(() => {
    if (!file || reveal?.path !== file.path) return;
    const old = compare && reveal.old;
    const model = old ? file.original : file.model;
    const line = Math.max(1, Math.min(reveal.line, model.getLineCount()));
    const timer = setTimeout(() => {
      flash.current.forEach((d) => d.clear());
      const ed = old ? diff.current?.getOriginalEditor() : active();
      ed?.revealLineInCenter(line);
      ed?.setPosition({ lineNumber: line, column: 1 });
      const marked = ed?.createDecorationsCollection([
        {
          range: new monaco.Range(line, 1, line, 1),
          options: {
            isWholeLine: true,
            className: "selectedLines",
            linesDecorationsClassName: "selectedGutter",
          },
        },
      ]);
      flash.current = marked ? [marked] : [];
    }, 30);
    return () => clearTimeout(timer);
  }, [file, reveal, compare]);
  React.useEffect(() => {
    if (!file || file.model.isDisposed()) return;
    monaco.editor.setModelMarkers(
      file.model,
      "impact",
      marks.map((m) => {
        const line = Math.max(1, Math.min(m.line, file.model.getLineCount()));
        return {
          message: m.text,
          severity:
            m.tone === "danger"
              ? monaco.MarkerSeverity.Error
              : monaco.MarkerSeverity.Warning,
          startLineNumber: line,
          endLineNumber: line,
          startColumn: file.model.getLineFirstNonWhitespaceColumn(line) || 1,
          endColumn: file.model.getLineMaxColumn(line),
        };
      }),
    );
  }, [file, marks]);
  return (
    <>
      <div className="bench-editor" hidden={compare} ref={plainHost} />
      <div className="bench-editor" hidden={!compare} ref={diffHost} />
    </>
  );
});

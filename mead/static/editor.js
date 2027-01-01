// Put the Quill editor on each text field. Without JavaScript, the field still works.
document.querySelectorAll("[data-editor]").forEach((wrapper) => {
  const textarea = wrapper.querySelector("textarea");
  const toolbar = wrapper.querySelector(".editor-toolbar");
  const surface = document.createElement("div");
  surface.lang = textarea.lang;
  textarea.after(surface);
  textarea.hidden = true;
  toolbar.hidden = false;

  const quill = new Quill(surface, {
    theme: "snow",
    formats: ["bold", "italic", "underline", "strike", "header", "list", "blockquote", "link"],
    // A Tab key that writes a tab would trap a keyboard user in the editor.
    modules: { toolbar, keyboard: { bindings: { tab: null } } },
  });
  quill.root.setAttribute("role", "textbox");
  quill.root.setAttribute("aria-multiline", "true");
  quill.root.setAttribute("aria-labelledby", `${textarea.id}_label`);
  quill.setContents(quill.clipboard.convert({ html: textarea.value }), "silent");

  quill.on("text-change", () => {
    // Quill writes every space as &nbsp;, which stops the line breaks.
    textarea.value = quill.getLength() > 1
      ? quill.getSemanticHTML().replaceAll("&nbsp;", " ")
      : "";
  });
});

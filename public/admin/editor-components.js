// Photos in the text only need the file. Replaces the built-in image component,
// which also asks for alt text, a title and a link (see field_defaults in config.yml).
CMS.registerEditorComponent({
  id: 'nuotrauka',
  label: 'Nuotrauka',
  icon: 'image',
  fields: [{ name: 'src', label: 'Nuotrauka', widget: 'image' }],
  // A Markdown image on its own line; any alt text or title in it is dropped on save.
  pattern: /^!\[[^\]]*\]\((?<src>[^)\s]+)(?:\s+"[^"]*")?\)$/m,
  toBlock: ({ src }) => (src ? `![](${src})` : ''),
  toPreview: ({ src }, getAsset) => {
    if (!src) return '';
    const img = document.createElement('img');
    img.src = String(getAsset(src) ?? src);
    img.alt = '';
    return img;
  },
});

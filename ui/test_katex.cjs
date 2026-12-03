const katex = require('katex');

const testMarkdown = `
### 🧮 8. Mathematical Formulations (LaTeX)

When we run local vector searches via \`turbovec\`, Google's **TurboQuant** uses the Quantized Johnson-Lindenstrauss (QJL) projection to compress high-dimensional vectors. The mathematical mapping is represented as:

$f(\\mathbf{x}) = \\text{sign}\\left(\\mathbf{R} \\mathbf{x}\\right) \\in \\{-1, 1\\}^k$

Where $\\mathbf{x} \\in \\mathbb{R}^d$ is the original high-dimensional embedding vector, $\\mathbf{R} \\in \\mathbb{R}^{k \\times d}$ is a random rotation matrix, and $k \\ll d$ represents the compressed dimension, preserving spatial relationships while reducing storage by up to **16x**.
`;

const parseMarkdown = (text) => {
  if (!text) return '';
  
  let html = text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

  const katexHtmlBlocks = [];
  
  // 1a. Extract Display Math $$...$$
  html = html.replace(/\$\$(.*?)\$\$/g, (match, eq) => {
    try {
      const rendered = katex.renderToString(eq, { displayMode: true, throwOnError: false });
      const placeholder = `%%KATEXHTMLINDEX${katexHtmlBlocks.length}%%`;
      katexHtmlBlocks.push(rendered);
      return placeholder;
    } catch (e) {
      return match;
    }
  });

  // 1b. Extract Display Math \[...\]
  html = html.replace(/\\\[([\s\S]*?)\\\]/g, (match, eq) => {
    try {
      const rendered = katex.renderToString(eq, { displayMode: true, throwOnError: false });
      const placeholder = `%%KATEXHTMLINDEX${katexHtmlBlocks.length}%%`;
      katexHtmlBlocks.push(rendered);
      return placeholder;
    } catch (e) {
      return match;
    }
  });

  // 1c. Extract Inline Math \(...\)
  html = html.replace(/\\\(([\s\S]*?)\\\)/g, (match, eq) => {
    try {
      const rendered = katex.renderToString(eq, { displayMode: false, throwOnError: false });
      const placeholder = `%%KATEXHTMLINDEX${katexHtmlBlocks.length}%%`;
      katexHtmlBlocks.push(rendered);
      return placeholder;
    } catch (e) {
      return match;
    }
  });

  // 1d. Extract Inline Math $...$
  html = html.replace(/\$([^\$\n]+?)\$/g, (match, eq) => {
    if (/[\\[\]{}_^\\]/g.test(eq) || eq.includes('\\') || eq.includes('<') || eq.includes('>') || eq.includes('=')) {
      try {
        const rendered = katex.renderToString(eq, { displayMode: false, throwOnError: false });
        const placeholder = `%%KATEXHTMLINDEX${katexHtmlBlocks.length}%%`;
        katexHtmlBlocks.push(rendered);
        return placeholder;
      } catch (e) {
        return match;
      }
    }
    return match;
  });

  // Apply some markdown formatting (bold)
  html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/_(?!_)(.*?)_/g, '<em>$1</em>');

  // Restore LaTeX placeholders
  katexHtmlBlocks.forEach((rendered, idx) => {
    const placeholder = `%%KATEXHTMLINDEX${idx}%%`;
    html = html.replace(placeholder, rendered);
  });

  return html;
};

console.log(parseMarkdown(testMarkdown));

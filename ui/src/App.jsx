import React, { useState, useEffect, useRef } from 'react';
import CalendarApp from './components/CalendarApp.jsx';
import katex from 'katex';
import 'katex/dist/katex.min.css';

// Helper: Extract attributes matching key="value", key='value', or key=value order-independently
const parseAttributes = (attrStr) => {
  const attrs = {};
  if (!attrStr) return attrs;

  const regex = /(\w+)=(?:"([^"]*)"|'([^']*)'|([^\s\n]+))/g;
  let match;
  while ((match = regex.exec(attrStr)) !== null) {
    const key = match[1].toLowerCase();
    const val = match[2] !== undefined ? match[2] : (match[3] !== undefined ? match[3] : match[4]);
    attrs[key] = val;
  }
  return attrs;
};

// Inline Markdown Parser for premium rendering of chat messages
const parseMarkdown = (text) => {
  if (!text) return '';

  let html = text;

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

  // 1. Parse Fenced Code Blocks (```code```)
  const codeBlocks = [];
  html = html.replace(/```([\s\S]*?)```/g, (match, code) => {
    const placeholder = `%%CODEBLOCKPLACEHOLDERINDEX${codeBlocks.length}%%`;
    codeBlocks.push(code);
    return placeholder;
  });

  // Escape HTML entities to prevent raw HTML injection
  html = html
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

  // Restore details/summary HTML tags for collapsible diagnostics
  html = html
    .replace(/&lt;details(\s+open)?&gt;/g, '<details$1 class="rich-accordion">')
    .replace(/&lt;\/details&gt;/g, '</details>')
    .replace(/&lt;summary&gt;/g, '<summary>')
    .replace(/&lt;\/summary&gt;/g, '</summary>');

  // 1.5 Parse general ASCII/Unicode Progress Bars in text
  const progLines = html.split('\n');
  for (let i = 0; i < progLines.length; i++) {
    const line = progLines[i];
    const progressMatch = line.match(/`?\[([█▇▆▅▄▃▂ ▒░▓#=|\-]+)\]`?\s*`?(\d+(?:\.\d+)?)%`?\s*(.*)/);
    if (progressMatch) {
      const barChars = progressMatch[1];
      const percent = parseFloat(progressMatch[2]);
      let detail = progressMatch[3].trim();

      // Clean up detail (remove wrapping italics/parentheses/backticks)
      detail = detail.replace(/^[\*\(_\s`|]+|[\*\)_\s`|]+$/g, '');
      detail = detail.replace(/^[-—–\s|]+/, '').trim();

      let label = 'Progress';

      // Check if previous line is a label/title (like * **CPU Utilization (11.4%)**)
      if (i > 0) {
        const prevLine = progLines[i - 1].trim();
        // Check for bullet list item: * **Label** or * Label or - **Label** or - Label
        const bulletMatch = prevLine.match(/^[\*\-]\s+(.*)$/);
        if (bulletMatch) {
          label = bulletMatch[1].replace(/^\*\*|\*\*$/g, '').trim();
          progLines[i - 1] = '';
        } else if (prevLine.startsWith('**') && prevLine.endsWith('**')) {
          label = prevLine.replace(/^\*\*|\*\*$/g, '').trim();
          progLines[i - 1] = '';
        } else if (prevLine.length > 0 && prevLine.length < 80 && !prevLine.includes('<') && !prevLine.includes('>')) {
          label = prevLine;
          progLines[i - 1] = '';
        }
      }

      // Let's decide on color
      let barColor = 'var(--status-thinking, #60a5fa)';
      const lowerLabel = label.toLowerCase();
      const lowerDetail = detail.toLowerCase();

      if (lowerDetail.includes('critical') || lowerDetail.includes('danger') || lowerDetail.includes('fail') || lowerDetail.includes('error') || lowerLabel.includes('error') || lowerLabel.includes('danger')) {
        barColor = 'var(--status-error, #f87171)';
      } else if (lowerDetail.includes('warning') || lowerDetail.includes('moderate') || lowerDetail.includes('pending') || lowerDetail.includes('setup') || lowerLabel.includes('warning') || lowerLabel.includes('pending')) {
        barColor = 'var(--status-approval, #eab308)';
      } else if (lowerDetail.includes('success') || lowerDetail.includes('complete') || lowerDetail.includes('done') || lowerDetail.includes('optimal') || lowerDetail.includes('perfect') || lowerLabel.includes('success') || lowerLabel.includes('optimal') || lowerLabel.includes('perfect')) {
        barColor = 'var(--status-running, #34d399)';
      }

      // Build gorgeous output HTML
      const progressHtml = `<div class="rich-progress-container">` +
        `<div class="rich-progress-info">` +
        `<span>${label}</span>` +
        `<span>${percent}% ${detail ? `(${detail})` : ''}</span>` +
        `</div>` +
        `<div class="rich-progress-track">` +
        `<div class="rich-progress-bar" style="width: ${percent}%; background: ${barColor};"></div>` +
        `</div>` +
        `</div>`;

      progLines[i] = progressHtml;
    }
  }
  html = progLines.filter(line => line !== '').join('\n');


  const processBlockquotes = (text) => {
    const blockLines = text.split('\n');
    let result = [];
    let inBlockquote = false;
    let currentBlock = [];

    const parseBlockquoteAlerts = (lines) => {
      const items = [];
      let currentItem = null;

      const emojiRegex = /^(\s*)([🔴🟡🟢🔵⚪⚠️📅💡🔔🎂🏥✈️⏰📌💪])\s*(.*)$/u;
      const boldEmojiRegex = /^(\s*)\*\*([🔴🟡🟢🔵⚪⚠️📅💡🔔🎂🏥✈️⏰📌💪])\s*(.*?)\*\*$/u;

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();
        if (!line) continue;

        let matchEmoji = line.match(emojiRegex);
        let matchBoldEmoji = line.match(boldEmojiRegex);
        let isBoldHeader = line.startsWith('**') && line.endsWith('**') && line.length < 80;

        if (matchBoldEmoji) {
          if (currentItem) items.push(currentItem);
          currentItem = {
            emoji: matchBoldEmoji[2],
            title: matchBoldEmoji[3],
            descriptionLines: []
          };
        } else if (matchEmoji) {
          if (currentItem) items.push(currentItem);
          currentItem = {
            emoji: matchEmoji[2],
            title: matchEmoji[3],
            descriptionLines: []
          };
        } else if (isBoldHeader) {
          if (currentItem) items.push(currentItem);
          const titleText = line.substring(2, line.length - 2).trim();
          currentItem = {
            emoji: '',
            title: titleText,
            descriptionLines: []
          };
        } else {
          if (currentItem) {
            currentItem.descriptionLines.push(lines[i]);
          } else {
            currentItem = {
              emoji: '',
              title: '',
              descriptionLines: [lines[i]]
            };
          }
        }
      }

      if (currentItem) {
        items.push(currentItem);
      }
      return items;
    };

    const renderBlockquote = (linesArray) => {
      const content = linesArray.join('<br/>');
      let typeClass = '';
      const lowerContent = content.toLowerCase();
      if (lowerContent.includes('⚠️') || lowerContent.includes('conflict') || lowerContent.includes('warning')) {
        typeClass = 'warning';
      } else if (lowerContent.includes('error') || lowerContent.includes('danger') || lowerContent.includes('critical')) {
        typeClass = 'danger';
      } else if (lowerContent.includes('success') || lowerContent.includes('resolved') || lowerContent.includes('completed')) {
        typeClass = 'success';
      } else if (lowerContent.includes('💡') || lowerContent.includes('insight') || lowerContent.includes('info')) {
        typeClass = 'info';
      }

      const items = parseBlockquoteAlerts(linesArray);
      if (items.length === 0) {
        return `<blockquote class="premium-blockquote ${typeClass}"><p>${content}</p></blockquote>`;
      }

      const itemsHtml = items.map((item, idx) => {
        const dividerHtml = idx > 0 ? `<div class="blockquote-alert-divider"></div>` : '';

        let headerHtml = '';
        if (item.emoji || item.title) {
          const emojiSpan = item.emoji ? `<span class="blockquote-alert-emoji">${item.emoji}</span>` : '';
          const titleSpan = item.title ? `<span class="blockquote-alert-title">${item.title}</span>` : '';
          headerHtml = `<div class="blockquote-alert-header">${emojiSpan}${titleSpan}</div>`;
        }

        const descHtml = item.descriptionLines.length > 0
          ? `<div class="blockquote-alert-description">${item.descriptionLines.join('<br/>')}</div>`
          : '';

        return `${dividerHtml}<div class="blockquote-alert-item">${headerHtml}${descHtml}</div>`;
      }).join('');

      return `<blockquote class="premium-blockquote ${typeClass}">${itemsHtml}</blockquote>`;
    };

    for (let i = 0; i < blockLines.length; i++) {
      const line = blockLines[i];
      const isBlockquoteLine = /^\s*(?:&gt;|>)\s*(.*)$/.test(line);

      if (isBlockquoteLine) {
        const match = line.match(/^\s*(?:&gt;|>)\s*(.*)$/);
        const content = match[1];
        if (!inBlockquote) {
          inBlockquote = true;
        }
        currentBlock.push(content);
      } else {
        if (inBlockquote) {
          const isEmpty = line.trim() === '';
          const isOtherBlock = /^\s*(?:#|\*|-|\d+\.|:::|\||&gt;|>)/.test(line);
          if (!isEmpty && !isOtherBlock) {
            currentBlock.push(line);
          } else {
            result.push(renderBlockquote(currentBlock));
            currentBlock = [];
            inBlockquote = false;
            result.push(line);
          }
        } else {
          result.push(line);
        }
      }
    }

    if (inBlockquote && currentBlock.length > 0) {
      result.push(renderBlockquote(currentBlock));
    }

    return result.join('\n');
  };

  html = processBlockquotes(html);

  // 2. Parse Tables
  const lines = html.split('\n');
  let inTable = false;
  let tableRows = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const isTableRow = /^\s*\|.*\|\s*$/.test(line);

    if (isTableRow) {
      if (!inTable) {
        inTable = true;
        tableRows = [line];
      } else {
        tableRows.push(line);
      }
      lines[i] = '';
    } else {
      if (inTable) {
        lines[i - tableRows.length] = parseMarkdownTable(tableRows);
        inTable = false;
        tableRows = [];
      }
    }
  }
  if (inTable && tableRows.length > 0) {
    lines[lines.length - tableRows.length] = parseMarkdownTable(tableRows);
  }

  html = lines.join('\n');

  // RESTORED: Parse Timelines
  html = html.replace(/::: timeline([\s\S]*?):::/g, (match, body) => {
    let itemsHtml = '';
    const eventRegex = /:\s*event\s+([^\n]*?)\n([\s\S]*?)(?=(?:\n:\s*event)|$)/g;
    let eventMatch;
    while ((eventMatch = eventRegex.exec(body)) !== null) {
      const attrStr = eventMatch[1];
      const content = eventMatch[2].trim();
      const attrs = parseAttributes(attrStr);
      const date = attrs.date || '';
      const title = attrs.title || '';
      const statusClass = attrs.status || ''; // e.g. 'active', 'failed', 'succeeded'
      const customColor = attrs.color ? `background: ${attrs.color}; box-shadow: 0 0 6px ${attrs.color};` : '';

      itemsHtml += `<div class="rich-timeline-item ${statusClass}">` +
        `<div class="rich-timeline-node" style="${customColor}"></div>` +
        `<div class="rich-timeline-header">` +
        `<span class="rich-timeline-date">${date}</span>` +
        `<span class="rich-timeline-title">${title}</span>` +
        `</div>` +
        `<div class="rich-timeline-content">${content}</div>` +
        `</div>`;
    }
    return `<div class="rich-timeline">${itemsHtml}</div>`;
  });

  // RESTORED: Parse Tabs
  html = html.replace(/::: tabs([\s\S]*?):::/g, (match, body) => {
    const tabRegex = /::\s*tab\s+([^\n]*?)\n([\s\S]*?)(?=(?:\n::\s*tab)|$)/g;
    let tabMatch;
    const tabs = [];
    while ((tabMatch = tabRegex.exec(body)) !== null) {
      const attrs = parseAttributes(tabMatch[1]);
      tabs.push({
        title: attrs.title || 'Tab',
        content: tabMatch[2].trim()
      });
    }

    if (tabs.length === 0) return match;

    const headersHtml = tabs.map((t, idx) =>
      `<button class="rich-tab-btn ${idx === 0 ? 'active' : ''}" onclick="const container = this.closest('.rich-tabs'); container.querySelectorAll('.rich-tab-btn').forEach(btn => btn.classList.remove('active')); container.querySelectorAll('.rich-tab-panel').forEach(p => p.classList.remove('active')); this.classList.add('active'); container.querySelectorAll('.rich-tab-panel')[${idx}].classList.add('active');">${t.title}</button>`
    ).join('');

    const panelsHtml = tabs.map((t, idx) =>
      `<div class="rich-tab-panel ${idx === 0 ? 'active' : ''}">${t.content}</div>`
    ).join('');

    return `<div class="rich-tabs"><div class="rich-tabs-header">${headersHtml}</div><div class="rich-tabs-content">${panelsHtml}</div></div>`;
  });

  // RESTORED: Parse Accordions
  html = html.replace(/::: accordion\s+([^\n]*?)\n([\s\S]*?):::/g, (match, attrStr, content) => {
    const attrs = parseAttributes(attrStr);
    const title = attrs.title || 'Details';
    return `<details class="rich-accordion"><summary>${title}</summary><div class="rich-accordion-content">${content.trim()}</div></details>`;
  });

  // ─── Card Icon System — 20-icon named SVG set ──────────────────────────
  const getCardIcon = (name) => {
    const icons = {
      cpu:     `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>`,
      ram:     `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="7" width="20" height="12" rx="2"/><path d="M6 7V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v2"/><line x1="6" y1="12" x2="6" y2="15"/><line x1="10" y1="12" x2="10" y2="15"/><line x1="14" y1="12" x2="14" y2="15"/><line x1="18" y1="12" x2="18" y2="15"/></svg>`,
      storage: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>`,
      network: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M1.42 9a16 16 0 0 1 21.16 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="20" r="1" fill="currentColor"/></svg>`,
      calendar:`<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>`,
      user:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
      dollar:  `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>`,
      chart:   `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/><line x1="2" y1="20" x2="22" y2="20"/></svg>`,
      task:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>`,
      rocket:  `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0"/><path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"/></svg>`,
      shield:  `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`,
      clock:   `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>`,
      check:   `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`,
      alert:   `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
      mail:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/></svg>`,
      code:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>`,
      star:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>`,
      tag:     `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>`,
      link:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>`,
      bolt:    `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>`,
    };
    return icons[name] || `<svg width="8" height="8" viewBox="0 0 8 8"><circle cx="4" cy="4" r="3" fill="currentColor" opacity="0.5"/></svg>`;
  };

  // Helper: parse a single card's attribute string + body into HTML
  const buildCard = (attrsAndBody) => {
    const firstNewline = attrsAndBody.indexOf('\n');
    const attrsLine = firstNewline !== -1 ? attrsAndBody.slice(0, firstNewline) : attrsAndBody;
    const cardContent = firstNewline !== -1 ? attrsAndBody.slice(firstNewline + 1).trim() : '';

    const attrs = parseAttributes(attrsLine);
    const title = attrs.title || '';
    const iconName = attrs.icon ? attrs.icon.toLowerCase().trim() : null;
    const isFeatured = attrs.featured !== undefined || /\bfeatured\b/.test(attrsLine);

    const iconSvg = iconName ? `<span class="rich-card-icon">${getCardIcon(iconName)}</span>` : '';
    const isLive = /status:\s*(active|live|running|online)/i.test(cardContent);
    const liveDot = isLive ? `<span class="rich-card-live-dot"></span>` : '';
    return `<div class="rich-card${isFeatured ? ' featured' : ''}">` +
      `<div class="rich-card-header">${iconSvg}${title}${liveDot}</div>` +
      `<div class="rich-card-body">${cardContent}</div>` +
      `</div>`;
  };

  // ─── Parse ::: card-row cols=N (OUTER — must run BEFORE standalone cards) ─
  html = html.replace(/::: card-row\s+cols=([\w-]+)([\s\S]*?):::/g, (match, cols, rowBody) => {
    const colsClassMap = { '2': 'cols-2', '3': 'cols-3', '4': 'cols-4', '2-1': 'cols-2-1', '1-2': 'cols-1-2' };
    const colsClass = colsClassMap[cols] || 'cols-2';
    let innerCardsHtml = '';
    const innerCardPattern = /:::[ \t]*card\s+([\s\S]*?):::/g;
    let m;
    while ((m = innerCardPattern.exec(rowBody)) !== null) {
      innerCardsHtml += buildCard(m[1]);
    }
    return `<div class="rich-card-row ${colsClass}" style="width: 100%; display: grid;">${innerCardsHtml}</div>`;
  });

  // ─── Parse standalone ::: card blocks (full-width, outside any row) ─────
  html = html.replace(/:::[ \t]*card\s+([\s\S]*?):::/g, (match, attrsAndBody) => {
    return buildCard(attrsAndBody);
  });


  // RESTORED: Parse Progress Bars
  html = html.replace(/::: progress\s+([^\n]*?)(?::::)?\s*$/gm, (match, attrStr) => {
    const attrs = parseAttributes(attrStr);
    const val = parseInt(attrs.value || '0');
    const max = parseInt(attrs.max || '100');
    const percent = Math.min(100, Math.round((val / max) * 100));
    const displayLabel = attrs.label || 'Progress';

    let barColor = attrs.color || 'var(--status-thinking, #60a5fa)';
    if (!attrs.color) {
      const lowerLabel = displayLabel.toLowerCase();
      if (lowerLabel.includes('storage') || lowerLabel.includes('error') || lowerLabel.includes('danger') || lowerLabel.includes('fail')) {
        barColor = 'var(--status-error, #f87171)';
      } else if (lowerLabel.includes('onboarding') || lowerLabel.includes('warning') || lowerLabel.includes('pending') || lowerLabel.includes('setup')) {
        barColor = 'var(--status-approval, #eab308)';
      } else if (lowerLabel.includes('success') || lowerLabel.includes('complete') || lowerLabel.includes('done') || lowerLabel.includes('optimal')) {
        barColor = 'var(--status-running, #34d399)';
      }
    }

    return `<div class="rich-progress-container">` +
      `<div class="rich-progress-info">` +
      `<span>${displayLabel}</span>` +
      `<span>${percent}%</span>` +
      `</div>` +
      `<div class="rich-progress-track">` +
      `<div class="rich-progress-bar" style="width: ${percent}%; background: ${barColor};"></div>` +
      `</div>` +
      `</div>`;
  });

  function parseMarkdownTable(rows) {
    if (rows.length < 2) return rows.join('\n');

    const headers = rows[0].split('|').map(c => c.trim()).filter((c, idx, arr) => idx > 0 && idx < arr.length - 1);
    const dataRows = rows.slice(2).map(r => {
      return r.split('|').map(c => c.trim()).filter((c, idx, arr) => idx > 0 && idx < arr.length - 1);
    });

    const headerHTML = headers.map(h => `<th style="padding: 8px 12px; border-bottom: 2px solid var(--border-color); text-align: left; font-weight: 600;">${h}</th>`).join('');
    const rowsHTML = dataRows.map(row => {
      const cellsHTML = row.map(cell => `<td style="padding: 8px 12px; border-bottom: 1px solid var(--border-color);">${cell}</td>`).join('');
      return `<tr>${cellsHTML}</tr>`;
    }).join('');

    return `<div style="overflow-x: auto; margin: var(--space-md) 0; border: 1px solid var(--border-color); border-radius: 12px; overflow: hidden;"><table style="width: 100%; border-collapse: collapse; border: none; font-size: 0.9em; background: rgba(0,0,0,0.15);">${headerHTML ? `<thead><tr>${headerHTML}</tr></thead>` : ''}<tbody>${rowsHTML}</tbody></table></div>`;
  }

  // 3. Headings
  html = html.replace(/^\s*######\s+(.*?)$/gm, '<h6>$1</h6>');
  html = html.replace(/^\s*#####\s+(.*?)$/gm, '<h5>$1</h5>');
  html = html.replace(/^\s*####\s+(.*?)$/gm, '<h4>$1</h4>');
  html = html.replace(/^\s*###\s+(.*?)$/gm, '<h3>$1</h3>');
  html = html.replace(/^\s*##\s+(.*?)$/gm, '<h2>$1</h2>');
  html = html.replace(/^\s*#\s+(.*?)$/gm, '<h1>$1</h1>');

  // 4. Horizontal Rules
  html = html.replace(/^\s*(-{3,})\s*$/gm, '<hr style="border: 0; border-top: 1px dashed var(--border-color); margin: var(--space-lg) 0;" />');

  // 5 & 6. Stateful Lists Parser
  const processLists = (text) => {
    const listLines = text.split('\n');
    let result = [];
    let listStack = [];

    for (let i = 0; i < listLines.length; i++) {
      const line = listLines[i];
      const ulMatch = line.match(/^(\s*)([\*\-])\s+(.*)$/);
      const olMatch = line.match(/^(\s*)(\d+)\.\s+(.*)$/);

      if (ulMatch || olMatch) {
        const match = ulMatch || olMatch;
        const indent = match[1].length;
        const type = ulMatch ? 'ul' : 'ol';
        const content = match[3];

        while (listStack.length > 0 && listStack[listStack.length - 1].indent > indent) {
          const popped = listStack.pop();
          result.push('</' + popped.type + '>');
        }

        if (listStack.length === 0 || listStack[listStack.length - 1].indent < indent) {
          listStack.push({ type, indent });
          result.push('<' + type + '>');
        } else if (listStack[listStack.length - 1].type !== type) {
          const popped = listStack.pop();
          result.push('</' + popped.type + '>');
          listStack.push({ type, indent });
          result.push('<' + type + '>');
        }

        result.push('<li>' + content + '</li>');
      } else {
        while (listStack.length > 0) {
          const popped = listStack.pop();
          result.push('</' + popped.type + '>');
        }
        result.push(line + '\n');
      }
    }

    while (listStack.length > 0) {
      const popped = listStack.pop();
      result.push('</' + popped.type + '>');
    }

    return result.join('');
  };

  html = processLists(html);

  // Parse checklists
  html = html.replace(/<li>\[ \] (.*?)<\/li>/g, '<li class="task-list-item"><input type="checkbox" disabled /> <span>$1</span></li>');
  html = html.replace(/<li>\[[xX]\] (.*?)<\/li>/g, '<li class="task-list-item checked-item"><input type="checkbox" checked disabled /> <span>$1</span></li>');
  html = html.replace(/<ul>(\s*<li class="task-list-item[\s\S]*?)<\/ul>/g, '<ul class="task-list">$1</ul>');

  // 7. Inline replacements
  html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\*(?!\*)(.*?)\*/g, '<em>$1</em>');
  html = html.replace(/_(?!_)(.*?)_/g, '<em>$1</em>');
  // 6.5 Parse Status Badge/Pill (e.g. `🔴 Critical`)
  html = html.replace(/`(🔴|🟡|🟢|🔵|⚪)\s*(.*?)`/g, (match, emoji, text) => {
    let className = 'neutral';
    if (emoji === '🔴') className = 'red';
    else if (emoji === '🟡') className = 'yellow';
    else if (emoji === '🟢') className = 'green';
    else if (emoji === '🔵') className = 'blue';
    return `<span class="status-pill ${className}">${emoji} ${text}</span>`;
  });

  // 6.7 Parse Key-Value System Badges (e.g. `Status: Operational`)
  html = html.replace(/`([^:\n`]+?):\s*([^`\n]+?)`/g, (match, key, val) => {
    let className = 'neutral';
    const lowerVal = val.toLowerCase();

    if (lowerVal.includes('critical') || lowerVal.includes('error') || lowerVal.includes('danger') || lowerVal.includes('fail')) {
      className = 'red';
    } else if (lowerVal.includes('warning') || lowerVal.includes('moderate') || lowerVal.includes('pending') || lowerVal.includes('high')) {
      className = 'yellow';
    } else if (lowerVal.includes('operational') || lowerVal.includes('active') || lowerVal.includes('secured') || lowerVal.includes('success') || lowerVal.includes('optimal') || lowerVal.includes('perfect') || lowerVal.includes('low') || lowerVal.includes('excellent')) {
      className = 'green';
    } else if (lowerVal.includes('windows') || lowerVal.includes('ubuntu') || lowerVal.includes('linux') || lowerVal.includes('mac')) {
      className = 'blue';
    }

    return `<span class="sys-badge ${className}"><span class="sys-badge-key">${key}:</span> <span class="sys-badge-val">${val}</span></span>`;
  });

  // Remove pipes between system badges
  html = html.replace(/<\/span>\s*\|\s*<span class="sys-badge/g, '</span> <span class="sys-badge');

  html = html.replace(/`(.*?)`/g, '<code>$1</code>');
  html = html.replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2" target="_blank" rel="noreferrer" style="color: var(--status-thinking); text-decoration: underline;">$1</a>');

  // 8. Restore Code Blocks
  codeBlocks.forEach((code, idx) => {
    // 8a. NEW: Parse JSON components
    let parsedJson = null;
    try {
      let cleanCode = code.trim();
      if (cleanCode.startsWith('json')) cleanCode = cleanCode.substring(4).trim();
      parsedJson = JSON.parse(cleanCode);
    } catch (e) { }

    if (parsedJson && typeof parsedJson === 'object' && parsedJson.type === 'system_status') {
      const badgesHtml = (parsedJson.badges || []).map(b =>
        `<span class="sys-status-badge ${b.tone || 'neutral'} ${b.mono ? 'mono' : ''}">${b.label}</span>`
      ).join('');

      const progressVal = parsedJson.progress?.value || 0;
      const progressLabel = parsedJson.progress?.label || 'Overall progress';

      const diagHtml = (parsedJson.diagnostics || []).map(d =>
        `<div class="sys-status-diag-item">
          <span class="sys-status-diag-icon">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>
          </span>
          <span class="sys-status-diag-label">${d.label}</span>
          <span class="sys-status-diag-detail">${d.detail}</span>
          <span class="sys-status-diag-val">${d.value}%</span>
        </div>`
      ).join('');

      const htmlOut = `<div class="sys-status-card">
        <div class="sys-status-header">
          <span style="color: #4ade80;">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>
          </span>
          ${parsedJson.title || 'System Status'}
        </div>
        <div class="sys-status-badges">${badgesHtml}</div>
        <div class="sys-status-progress-container">
          <div class="sys-status-progress-info">
            <span>${progressLabel}</span>
            <span>${progressVal}%</span>
          </div>
          <div class="sys-status-progress-track">
            <div class="sys-status-progress-bar" style="width: ${progressVal}%;"></div>
          </div>
        </div>
        <div class="sys-status-diagnostics-header">Diagnostics</div>
        <div class="sys-status-diag-list">${diagHtml}</div>
      </div>`;
      html = html.replace(`%%CODEBLOCKPLACEHOLDERINDEX${idx}%%`, htmlOut);
      return;
    }

    // 8b. RESTORED: Parse Compression Stats
    const parseCompressionStats = (codeStr) => {
      const lines = codeStr.split('\n');
      let origLabel = 'FAISS', origSize = '31.0 GB', compLabel = 'turbovec', compSize = '4.0 GB', savedText = '';
      let foundOrig = false, foundComp = false;

      lines.forEach(line => {
        if (/Original Size/i.test(line)) {
          foundOrig = true;
          const labelMatch = line.match(/\((.*?)\)/);
          if (labelMatch) origLabel = labelMatch[1];
          const sizeMatch = line.match(/(\d+(?:\.\d+)?\s*(?:GB|MB|KB|B))/i);
          if (sizeMatch) origSize = sizeMatch[1];
        } else if (/Compressed/i.test(line)) {
          foundComp = true;
          const labelMatch = line.match(/\((.*?)\)/);
          if (labelMatch) compLabel = labelMatch[1];
          const sizeMatch = line.match(/(\d+(?:\.\d+)?\s*(?:GB|MB|KB|B))/i);
          if (sizeMatch) compSize = sizeMatch[1];
          const savedMatch = line.match(/\]\s*\((.*?)\)/);
          if (savedMatch) savedText = savedMatch[1];
        }
      });

      if (!foundOrig || !foundComp) return null;

      const getBytes = (sizeStr) => {
        const match = sizeStr.match(/(\d+(?:\.\d+)?)\s*(GB|MB|KB|B)/i);
        if (!match) return 1;
        const val = parseFloat(match[1]);
        const unit = match[2].toUpperCase();
        if (unit === 'GB') return val * 1024 * 1024 * 1024;
        if (unit === 'MB') return val * 1024 * 1024;
        if (unit === 'KB') return val * 1024;
        return val;
      };

      const origBytes = getBytes(origSize);
      const compBytes = getBytes(compSize);
      const ratio = (origBytes / compBytes).toFixed(1);
      const percentSaved = compBytes < origBytes ? ((1 - compBytes / origBytes) * 100).toFixed(1) + '%' : '0%';

      return {
        origLabel,
        origSize,
        compLabel,
        compSize,
        ratio,
        percentSaved,
        savedText: savedText || `${percentSaved} space saved`
      };
    };

    // 8c. RESTORED: Parse ASCII Progress
    const parseAsciiProgress = (codeStr) => {
      const lines = codeStr.split('\n');
      let status = null;
      let details = null;
      let percent = null;
      let label = null;

      lines.forEach(line => {
        if (/Status:/i.test(line)) {
          status = line.replace(/Status:/i, '').trim();
        } else if (/\-?\s*Details:/i.test(line)) {
          details = line.replace(/\-?\s*Details:/i, '').trim();
        } else {
          const match = line.match(/\[([█▇▆▅▄▃▂ ▒░▓#=|\-]+)\]\s*(\d+(?:\.\d+)?)%\s*(.*)/);
          if (match) {
            percent = parseFloat(match[2]);
            label = match[3].trim();
          }
        }
      });

      if (percent === null) return null;

      return { status, details, percent, label };
    };

    const compStats = parseCompressionStats(code);
    const asciiStats = parseAsciiProgress(code);

    if (compStats) {
      const { origLabel, origSize, compLabel, compSize, ratio, percentSaved, savedText } = compStats;
      const compressedPercent = Math.max(8, Math.round((1 / ratio) * 100)); // min 8% for visibility

      let statsHtml = `<div style="margin: 16px 0; display: flex; flex-direction: column; gap: 4px;">`;
      statsHtml += `<div style="font-size: 0.85rem; color: var(--text-secondary); display: flex; align-items: center; gap: 6px; margin-bottom: 4px;"><div style="width: 4px; height: 4px; border-radius: 50%; background: var(--status-running, #34d399);"></div>Database Compression Comparison</div>`;

      const barColor = 'var(--status-running, #34d399)';

      statsHtml += `<div class="rich-progress-container" style="margin: 0;">` +
        `<div class="rich-progress-info">` +
        `<span>${compLabel || 'Compressed'} (${origSize} &rarr; ${compSize})</span>` +
        `<span>${percentSaved} saved</span>` +
        `</div>` +
        `<div class="rich-progress-track">` +
        `<div class="rich-progress-bar" style="width: ${compressedPercent}%; background: ${barColor};"></div>` +
        `</div>` +
        `</div>`;
      statsHtml += `<div style="font-size: 0.85rem; color: var(--text-muted); margin-top: 6px; line-height: 1.4;">Achieved ${ratio}x compression ratio</div>`;
      statsHtml += `</div>`;

      html = html.replace(`%%CODEBLOCKPLACEHOLDERINDEX${idx}%%`, statsHtml);
    } else if (asciiStats) {
      const { status, details, percent, label } = asciiStats;
      let htmlOut = `<div style="margin: 16px 0; display: flex; flex-direction: column; gap: 4px;">`;
      if (status) {
        htmlOut += `<div style="font-size: 0.85rem; color: var(--text-secondary); display: flex; align-items: center; gap: 6px; margin-bottom: 4px;"><div style="width: 4px; height: 4px; border-radius: 50%; background: var(--status-approval);"></div>${status}</div>`;
      }

      let barColor = 'var(--status-thinking, #60a5fa)';
      const lowerLabel = (label || '').toLowerCase();
      if (lowerLabel.includes('storage') || lowerLabel.includes('error') || lowerLabel.includes('danger') || lowerLabel.includes('fail')) {
        barColor = 'var(--status-error, #f87171)';
      } else if (lowerLabel.includes('onboarding') || lowerLabel.includes('warning') || lowerLabel.includes('pending') || lowerLabel.includes('setup')) {
        barColor = 'var(--status-approval, #eab308)';
      } else if (lowerLabel.includes('success') || lowerLabel.includes('complete') || lowerLabel.includes('done') || lowerLabel.includes('optimal')) {
        barColor = 'var(--status-running, #34d399)';
      }

      htmlOut += `<div class="rich-progress-container" style="margin: 0;">` +
        `<div class="rich-progress-info">` +
        `<span>${label || 'Progress'}</span>` +
        `<span>${percent}%</span>` +
        `</div>` +
        `<div class="rich-progress-track">` +
        `<div class="rich-progress-bar" style="width: ${percent}%; background: ${barColor};"></div>` +
        `</div>` +
        `</div>`;
      if (details) {
        htmlOut += `<div style="font-size: 0.85rem; color: var(--text-muted); margin-top: 6px; line-height: 1.4;">${details}</div>`;
      }
      htmlOut += `</div>`;
      html = html.replace(`%%CODEBLOCKPLACEHOLDERINDEX${idx}%%`, htmlOut);
    } else {
      html = html.replace(`%%CODEBLOCKPLACEHOLDERINDEX${idx}%%`, `<pre style="font-family: var(--font-mono); background: rgba(0,0,0,0.4); padding: var(--space-md); border-radius: var(--border-radius-sm); overflow-x: auto; border: 1px solid var(--border-color); margin: var(--space-md) 0;"><code style="background: transparent; padding: 0;">${code}</code></pre>`);
    }
  });

  // 9. Newlines outside tags to breaks
  const paragraphSegments = html.split(/(<pre[\s\S]*?<\/pre>|<table[\s\S]*?<\/table>|<ul[\s\S]*?<\/ul>|<ol[\s\S]*?<\/ol>|<h\d[\s\S]*?<\/h\d>|<blockquote[\s\S]*?<\/blockquote>|<hr.*?\/>)/);
  for (let i = 0; i < paragraphSegments.length; i++) {
    if (!paragraphSegments[i].startsWith('<pre') &&
      !paragraphSegments[i].startsWith('<table') &&
      !paragraphSegments[i].startsWith('<ul') &&
      !paragraphSegments[i].startsWith('<ol') &&
      !paragraphSegments[i].startsWith('<h') &&
      !paragraphSegments[i].startsWith('<blockquote') &&
      !paragraphSegments[i].startsWith('<hr')) {
      paragraphSegments[i] = paragraphSegments[i].replace(/\n/g, '<br/>');
    }
  }

  let resultHtml = paragraphSegments.join('');
  // Restore KaTeX placeholders
  katexHtmlBlocks.forEach((rendered, idx) => {
    const placeholder = `%%KATEXHTMLINDEX${idx}%%`;
    resultHtml = resultHtml.replace(placeholder, rendered);
  });
  return resultHtml;
};

// Simplified diff helper
const computeDiff = (original, modified) => {
  const origLines = (original || '').split('\n');
  const modLines = (modified || '').split('\n');
  const diff = [];
  const maxLines = Math.max(origLines.length, modLines.length);

  for (let i = 0; i < maxLines; i++) {
    const orig = origLines[i];
    const mod = modLines[i];
    if (orig === mod) {
      if (orig !== undefined) diff.push({ type: 'normal', text: orig });
    } else {
      if (orig !== undefined) diff.push({ type: 'removed', text: orig });
      if (mod !== undefined) diff.push({ type: 'added', text: mod });
    }
  }
  return diff;
};
const formatSystemTime = (date) => {
  const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const dayName = days[date.getDay()];
  const monthName = months[date.getMonth()];
  const dateNum = date.getDate();
  let hours = date.getHours();
  const minutes = String(date.getMinutes()).padStart(2, '0');
  const ampm = hours >= 12 ? 'PM' : 'AM';
  hours = hours % 12;
  hours = hours ? hours : 12;
  return `${dayName} ${monthName} ${dateNum}   ${hours}:${minutes} ${ampm}`;
};


// Minimalist, Luxurious Custom Icon Engine
function ABIcon({ name, size = 16, strokeWidth = 1.5, className = '', style = {} }) {
  const defaultStyles = {
    display: 'inline-block',
    verticalAlign: 'middle',
    ...style
  };

  switch (name) {
    case 'warning':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" />
          <line x1="12" y1="9" x2="12" y2="13" />
          <line x1="12" y1="17" x2="12.01" y2="17" />
        </svg>
      );
    case 'key':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="m21 2-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0 1.5 1.5M15.5 7.5 14 6" />
        </svg>
      );
    case 'check':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <polyline points="20 6 9 17 4 12" />
        </svg>
      );
    case 'tool':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
        </svg>
      );
    case 'file':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z" />
          <path d="M14 2v4a2 2 0 0 0 2 2h4" />
        </svg>
      );
    case 'edit':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
          <path d="M18.5 2.5a2.121 2.121 0 1 1 3 3L12 15l-4 1 1-4Z" />
        </svg>
      );
    case 'python':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M12 2A10 10 0 0 0 2 12c0 2.2.7 4.2 2 5.8l2-2A7.2 7.2 0 0 1 6 12a6 6 0 0 1 6-6h3a3 3 0 0 0 3-3V2H12zM12 22A10 10 0 0 0 22 12c0-2.2-.7-4.2-2-5.8l-2 2a7.2 7.2 0 0 1 0 3.8 6 6 0 0 1-6 6H9a3 3 0 0 0-3 3v1h6z" />
        </svg>
      );
    case 'search':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <circle cx="11" cy="11" r="8" />
          <line x1="21" y1="21" x2="16.65" y2="16.65" />
        </svg>
      );
    case 'terminal':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <polyline points="4 17 10 11 4 5" />
          <line x1="12" y1="19" x2="20" y2="19" />
        </svg>
      );
    case 'time':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <circle cx="12" cy="12" r="10" />
          <polyline points="12 6 12 12 16 14" />
        </svg>
      );
    case 'calendar':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
          <line x1="16" y1="2" x2="16" y2="6" />
          <line x1="8" y1="2" x2="8" y2="6" />
          <line x1="3" y1="10" x2="21" y2="10" />
        </svg>
      );
    case 'bell':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
          <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>
      );
    case 'lock':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
          <path d="M7 11V7a5 5 0 0 1 10 0v4" />
        </svg>
      );
    case 'brain':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M9.5 2A2.5 2.5 0 0 1 12 4.5v15a2.5 2.5 0 0 1-4.96-.44 2.5 2.5 0 0 1 0-3.12 3 3 0 0 1 0-3.88 2.5 2.5 0 0 1 0-3.12A2.5 2.5 0 0 1 9.5 2Z" />
          <path d="M14.5 2A2.5 2.5 0 0 0 12 4.5v15a2.5 2.5 0 0 0 4.96-.44 2.5 2.5 0 0 0 0-3.12 3 3 0 0 0 0-3.88 2.5 2.5 0 0 0 0-3.12A2.5 2.5 0 0 0 14.5 2Z" />
        </svg>
      );
    case 'briefcase':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <rect x="2" y="7" width="20" height="14" rx="2" ry="2" />
          <path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16" />
        </svg>
      );
    case 'home':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
          <polyline points="9 22 9 12 15 12 15 22" />
        </svg>
      );
    case 'fire':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 3.5z" />
        </svg>
      );
    case 'zap':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
        </svg>
      );
    case 'stop':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <rect x="4" y="4" width="16" height="16" rx="2" />
        </svg>
      );
    case 'close':
      return (
        <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" style={defaultStyles} className={className}>
          <line x1="18" y1="6" x2="6" y2="18" />
          <line x1="6" y1="6" x2="18" y2="18" />
        </svg>
      );
    default:
      return null;
  }
}


// ABLockScreen - macOS inspired luxurious lock screen
function ABLockScreen({ isUnlocking, onUnlock, sysInfo }) {
  const [timeStr, setTimeStr] = useState('');
  const [dateStr, setDateStr] = useState('');

  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      setTimeStr(now.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false }));
      setDateStr(now.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' }));
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  // Listen for Enter key globally to unlock
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Enter') {
        onUnlock();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onUnlock]);

  return (
    <div className={`lockscreen-overlay ${isUnlocking ? 'unlocking' : ''}`}>
      {/* Sonoma Wavy Dark Mesh Background */}
      <div className="lockscreen-sonoma-bg">
        <svg viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" className="lockscreen-sonoma-svg">
          <defs>
            <linearGradient id="bg-grad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#080914" />
              <stop offset="50%" stopColor="#030407" />
              <stop offset="100%" stopColor="#010203" />
            </linearGradient>

            <linearGradient id="wave-cyan" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#0a2e5c" stopOpacity="0.8" />
              <stop offset="50%" stopColor="#0b4a75" stopOpacity="0.4" />
              <stop offset="100%" stopColor="transparent" stopOpacity="0" />
            </linearGradient>

            <linearGradient id="wave-green" x1="0%" y1="100%" x2="100%" y2="0%">
              <stop offset="0%" stopColor="#07301c" stopOpacity="0.75" />
              <stop offset="40%" stopColor="#0f4523" stopOpacity="0.5" />
              <stop offset="100%" stopColor="transparent" stopOpacity="0" />
            </linearGradient>

            <linearGradient id="wave-purple" x1="100%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor="#3b0f5c" stopOpacity="0.8" />
              <stop offset="60%" stopColor="#220640" stopOpacity="0.3" />
              <stop offset="100%" stopColor="transparent" stopOpacity="0" />
            </linearGradient>

            <linearGradient id="wave-crimson" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor="#4c081e" stopOpacity="0.7" />
              <stop offset="50%" stopColor="#21030d" stopOpacity="0.2" />
              <stop offset="100%" stopColor="transparent" stopOpacity="0" />
            </linearGradient>
          </defs>

          <rect width="1440" height="900" fill="url(#bg-grad)" />
          <path d="M 0,0 L 1440,0 L 1440,650 C 1100,750 900,400 500,600 C 200,750 0,600 0,600 Z" fill="url(#wave-cyan)" className="sonoma-path-1" />
          <path d="M 0,900 L 1440,900 L 1440,500 C 1200,300 950,700 600,550 C 300,400 0,680 0,680 Z" fill="url(#wave-green)" className="sonoma-path-2" />
          <path d="M 1440,0 L 1440,550 C 1100,450 850,200 500,350 C 200,480 0,350 0,350 L 0,0 Z" fill="url(#wave-purple)" className="sonoma-path-3" />
          <path d="M 0,0 C 300,100 500,50 800,250 C 1100,450 1440,300 1440,300 L 1440,0 Z" fill="url(#wave-crimson)" className="sonoma-path-4" />
        </svg>
        <div className="lockscreen-sonoma-blur" />
      </div>

      <div className="lockscreen-content">
        <div className="lockscreen-time-container">
          <div className="lockscreen-date">{dateStr}</div>
          <div className="lockscreen-time">{timeStr}</div>
          <div className="lockscreen-username">Agent Black OS</div>
        </div>

        <div className="lockscreen-bottom-container">
          <div className="lockscreen-unlock-indicator">
            <svg className="lockscreen-lock-icon" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
            <span className="lockscreen-unlock-text">Press Enter to Unlock</span>
          </div>
        </div>
      </div>
    </div>
  );
}

// Real-time API key retry countdown component
function ApiRetryCountdown({ item, inline = false }) {
  const { payload, isCompleted } = item;
  const [secondsLeft, setSecondsLeft] = useState(payload.seconds || 30);

  useEffect(() => {
    setSecondsLeft(payload.seconds || 30);
  }, [payload.seconds]);

  useEffect(() => {
    if (isCompleted || secondsLeft <= 0) return;
    const timer = setInterval(() => {
      setSecondsLeft(s => Math.max(0, s - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [secondsLeft, isCompleted]);

  if (inline) {
    return (
      <span className={isCompleted ? '' : 'pulsing'}>
        <strong>Rate Limit Exceeded ({payload.error}):</strong> Retrying in <span className="retry-countdown-badge">{secondsLeft}s</span> (Attempt {payload.attempt}/{payload.max_attempts})
      </span>
    );
  }

  return (
    <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
      <div className={`api-status-pill retry ${isCompleted ? '' : 'pulsing'}`}>
        <ABIcon name="warning" size={14} style={{ marginRight: '6px' }} />
        <strong>Rate Limit Exceeded ({payload.error}):</strong> Retrying in <span className="retry-countdown-badge">{secondsLeft}s</span> (Attempt {payload.attempt}/{payload.max_attempts})
      </div>
    </div>
  );
}

// Unified API Status Group Card component (for rate limit retries only)
function ApiStatusGroupCard({ group }) {
  const [isExpanded, setIsExpanded] = useState(false);
  const items = group.items;

  if (items.length === 0) return null;

  const latestItem = items[items.length - 1];

  const renderEventRow = (item, isLatest = false) => {
    const { status, payload, isCompleted } = item;

    if (status === 'rate_limit_retry') {
      return (
        <div key={item.id} className="api-group-row retry">
          <ABIcon name="warning" size={13} className="api-group-row-icon" />
          <span className="api-group-row-text">
            {isLatest && !isCompleted ? (
              <ApiRetryCountdown item={item} inline={true} />
            ) : (
              <span>
                <strong>Rate Limit Exceeded ({payload.error}):</strong> Retrying in <span className="retry-countdown-badge">{payload.seconds || 30}s</span> (Attempt {payload.attempt}/{payload.max_attempts})
              </span>
            )}
          </span>
        </div>
      );
    }
    return null;
  };

  return (
    <div className="api-status-group-card">
      <div className="api-status-group-header" onClick={() => setIsExpanded(!isExpanded)}>
        <div className="api-status-group-title">
          <ABIcon name="activity" size={14} className="api-group-title-icon" />
          <span>Rate Limit Retries</span>
          <span className="api-status-group-badge">{items.length} {items.length === 1 ? 'attempt' : 'attempts'}</span>
        </div>
        <div className="api-status-group-toggle">
          {isExpanded ? 'Hide Details' : 'Show Details'}
          <ABIcon name={isExpanded ? 'chevron-up' : 'chevron-down'} size={14} style={{ marginLeft: '4px' }} />
        </div>
      </div>

      {isExpanded && (
        <div className="api-status-group-body">
          {items.map((item, index) => renderEventRow(item, index === items.length - 1))}
        </div>
      )}
    </div>
  );
}

// Inline timeline component for key switches and limits
function ApiStatusNode({ item }) {
  const { status, payload } = item;

  if (status === 'api_key_changing') {
    return (
      <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
        <div className="api-status-pill changing">
          <ABIcon name="key" size={14} style={{ marginRight: '6px' }} />
          <strong>Swapping API Key:</strong> Exceeded {payload.old_key} → Swapping model {payload.model} to {payload.next_key}...
        </div>
      </div>
    );
  }

  if (status === 'api_key_changed') {
    return (
      <div style={{ display: 'flex', justifyContent: 'flex-start' }}>
        <div className="api-status-pill changed">
          <ABIcon name="check" size={14} style={{ marginRight: '6px' }} />
          <strong>Key Swapped:</strong> Active key is now {payload.new_key} for {payload.model}.
        </div>
      </div>
    );
  }

  if (status === 'rate_limit_retry') {
    return <ApiRetryCountdown item={item} />;
  }

  return null;
}


export default function App() {
  const theme = 'obsidian';
  const density = 'compact';

  // Lock screen states
  const [isLocked, setIsLocked] = useState(false);
  const [isUnlocking, setIsUnlocking] = useState(false);



  // Session & Agent States
  const [sessions, setSessions] = useState([]);
  const [currentSessionId, setCurrentSessionId] = useState('');
  const currentSessionIdRef = useRef('');
  const [sessionGoal, setSessionGoal] = useState('');
  const [sessionStatus, setSessionStatus] = useState('idle'); // idle, running, thinking, awaiting_approval, error, completed
  const [runningSeconds, setRunningSeconds] = useState(0);
  const [activeKeyDisplay, setActiveKeyDisplay] = useState('');
  const [cardHeights, setCardHeights] = useState({});

  useEffect(() => {
    currentSessionIdRef.current = currentSessionId;
  }, [currentSessionId]);

  // Inactivity auto-lock listener (5 minutes)
  useEffect(() => {
    const isAgentActive = ['running', 'thinking', 'queued', 'cancelling'].includes(sessionStatus);
    if (isLocked || isAgentActive) return;

    let idleTimer;
    const idleTimeoutMs = 300000; // 5 minutes

    const resetIdleTimer = () => {
      if (idleTimer) clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        setIsLocked(true);
      }, idleTimeoutMs);
    };

    const events = ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart'];
    events.forEach(evt => window.addEventListener(evt, resetIdleTimer));
    resetIdleTimer();

    return () => {
      if (idleTimer) clearTimeout(idleTimer);
      events.forEach(evt => window.removeEventListener(evt, resetIdleTimer));
    };
  }, [isLocked, sessionStatus]);

  // Handle ResizeObserver height messages from sandboxed custom card iframes.
  // We store each card's reported height in a central React state.
  // This prevents React's re-render cycles from resetting dynamic DOM styling changes back to default values.
  useEffect(() => {
    const handleIframeResize = (event) => {
      if (event.data && typeof event.data === 'object') {
        // New robust way with explicit cardId sent by our injected script
        if (event.data.type === 'iframe_resize' && event.data.cardId && event.data.height) {
          const { cardId, height } = event.data;
          setCardHeights((prev) => {
            const current = prev[cardId] || 0;
            if (current === height) return prev;
            return { ...prev, [cardId]: height };
          });
          return;
        }

      }
    };
    window.addEventListener('message', handleIframeResize);
    return () => window.removeEventListener('message', handleIframeResize);
  }, []);

  const handleUnlock = () => {
    setIsUnlocking(true);
    setTimeout(() => {
      setIsLocked(false);
      setIsUnlocking(false);
    }, 400);
  };

  // Track running duration in seconds when agent is active
  const runningTimerRef = useRef(null);
  useEffect(() => {
    const isRunning = ['running', 'thinking', 'queued', 'cancelling'].includes(sessionStatus);
    if (isRunning) {
      setRunningSeconds(0);
      runningTimerRef.current = setInterval(() => {
        setRunningSeconds(s => s + 1);
      }, 1000);
    } else {
      if (runningTimerRef.current) {
        clearInterval(runningTimerRef.current);
        runningTimerRef.current = null;
      }
    }
    return () => {
      if (runningTimerRef.current) {
        clearInterval(runningTimerRef.current);
      }
    };
  }, [sessionStatus]);

  // Timeline representing the sequential stream (Thoughts, User requests, Tool executions, Results)
  const [timeline, setTimeline] = useState([]);
  const [inputMessage, setInputMessage] = useState('');
  const [consoleLogs, setConsoleLogs] = useState([]);
  const [sysInfo, setSysInfo] = useState({ cpu: 0, ram: 0, disk: 0, keys_loaded: 0, status: 'offline' });
  const [activeNotifications, setActiveNotifications] = useState([]);
  const [approvalRequest, setApprovalRequest] = useState(null);

  // Scratchpad, Memory, Calendar States
  const [scratchpadContent, setScratchpadContent] = useState('');
  const [scratchpadOriginal, setScratchpadOriginal] = useState('');
  const [scratchpadSaved, setScratchpadSaved] = useState(true);
  const [memories, setMemories] = useState({ profile: {}, facts: [] });
  const [calendarEvents, setCalendarEvents] = useState([]);
  const [reminders, setReminders] = useState([]);

  // Sidebar Workspace layout for files
  const [activePanel, setActivePanel] = useState(null); // null, 'workspace'
  const [workspaceTab, setWorkspaceTab] = useState('editor'); // editor, diff
  const [openFile, setOpenFile] = useState(null); // { path: '', content: '', original: '', title: '', type: 'file'|'scratchpad', error?: '' }
  const [expandedToolCallIds, setExpandedToolCallIds] = useState(new Set());
  const [workspaceMessage, setWorkspaceMessage] = useState({ type: '', text: '' });

  // UNIX/OS window coordinates and active focus states
  const [windows, setWindows] = useState({
    calendar: { open: false, x: 140, y: 70, width: 850, height: 560, zIndex: 10, maximized: false, minimized: false },
    vault: { open: false, x: 190, y: 110, width: 880, height: 530, zIndex: 11, maximized: false, minimized: false },
    todo: { open: false, x: 240, y: 150, width: 640, height: 480, zIndex: 12, maximized: false, minimized: false }
  });
  const [activeDragWindow, setActiveDragWindow] = useState(null);
  const dragStartOffset = useRef({ x: 0, y: 0 });
  const [maxZIndex, setMaxZIndex] = useState(25);

  // Calendar App State
  const [calYear, setCalYear] = useState(new Date().getFullYear());
  const [calMonth, setCalMonth] = useState(new Date().getMonth());
  const [showAddEventModal, setShowAddEventModal] = useState(false);
  const [newEvent, setNewEvent] = useState({ title: '', category: 'meeting', importance: 'medium', year: 2026, month: 6, day: 9, hour: 10, minute: 0, location: '', description: '' });

  // Vault App State
  const [vaultUnlocked, setVaultUnlocked] = useState(false);
  const [vaultPinInput, setVaultPinInput] = useState('');
  const [vaultEntries, setVaultEntries] = useState([]);
  const [selectedEntry, setSelectedEntry] = useState(null);
  const [showAddEntryModal, setShowAddEntryModal] = useState(false);
  const [newEntry, setNewEntry] = useState({ name: '', category: 'work', platform: '', email: '', username: '', password: '', recovery_email: '', phone_number: '', notes: '', has_2fa: false });
  const [vaultStatusMsg, setVaultStatusMsg] = useState('');

  // Todo App State
  const [newTodoItem, setNewTodoItem] = useState({ text: '', category: 'work' });

  // Snooze and Reschedule Toggles
  const [showSnoozeId, setShowSnoozeId] = useState(null);
  const [showRescheduleId, setShowRescheduleId] = useState(null);
  const [rescheduleTime, setRescheduleTime] = useState('');

  // Clock
  const [systemTime, setSystemTime] = useState(new Date());

  // Refs
  const ws = useRef(null);
  const timelineEndRef = useRef(null);
  const consoleEndRef = useRef(null);

  // Setup URLs
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsHost = window.location.port === '5173' ? 'localhost:8000' : window.location.host;
  const wsUrl = `${protocol}//${wsHost}/ws`;
  const apiHost = window.location.port === '5173' ? 'http://localhost:8000' : '';

  // Apply classes to Body
  useEffect(() => {
    document.body.className = `theme-${theme} density-${density}`;
  }, [theme, density]);



  // Clock runner
  useEffect(() => {
    const timer = setInterval(() => setSystemTime(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  // Window depth layering focus
  const bringToFront = (winName) => {
    setMaxZIndex(prev => {
      const next = prev + 1;
      setWindows(wins => ({
        ...wins,
        [winName]: { ...wins[winName], zIndex: next }
      }));
      return next;
    });
  };

  // Window drag events
  const handleWindowHeaderMouseDown = (e, winName) => {
    if (e.target.classList.contains('os-window-dot')) return;
    bringToFront(winName);
    setActiveDragWindow(winName);
    const win = windows[winName];
    dragStartOffset.current = {
      x: e.clientX - win.x,
      y: e.clientY - win.y
    };
  };

  useEffect(() => {
    const handleMouseMove = (e) => {
      if (!activeDragWindow) return;
      const win = windows[activeDragWindow];
      if (win.maximized) return; // disable dragging on maximized view
      setWindows(prev => ({
        ...prev,
        [activeDragWindow]: {
          ...prev[activeDragWindow],
          x: e.clientX - dragStartOffset.current.x,
          y: e.clientY - dragStartOffset.current.y
        }
      }));
    };

    const handleMouseUp = () => {
      setActiveDragWindow(null);
    };

    if (activeDragWindow) {
      document.addEventListener('mousemove', handleMouseMove);
      document.addEventListener('mouseup', handleMouseUp);
    }
    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };
  }, [activeDragWindow, windows]);

  // Scroll Timeline Helper
  const scrollChatBottom = () => {
    scrollToBottom(timelineEndRef);
  };

  const scrollToBottom = (ref) => {
    if (ref.current) {
      ref.current.scrollIntoView({ behavior: 'smooth' });
    }
  };

  useEffect(() => {
    scrollChatBottom();
  }, [timeline]);

  // Initial Data Load & Refresh Loop
  useEffect(() => {
    fetchSessions();
    fetchSysInfo();
    fetchScratchpad();
    fetchCalendar();
    fetchReminders();
    fetchMemories();
    checkVaultLockStatus();

    const interval = setInterval(() => {
      fetchSysInfo();
      fetchCalendar();
      fetchReminders();
      fetchMemories();
      if (vaultUnlocked) fetchVaultEntries();
    }, 10000);

    return () => clearInterval(interval);
  }, [currentSessionId, vaultUnlocked]);

  // Connect WebSockets
  useEffect(() => {
    connectWS();
    return () => {
      if (ws.current) ws.current.close();
    };
  }, []);

  function connectWS() {
    console.log("Connecting WebSocket to", wsUrl);
    ws.current = new WebSocket(wsUrl);

    ws.current.onopen = () => {
      console.log("WebSocket connected successfully.");
      setSysInfo(prev => ({ ...prev, status: 'online' }));
    };

    ws.current.onclose = () => {
      console.log("WebSocket disconnected. Retrying in 3 seconds...");
      setSysInfo(prev => ({ ...prev, status: 'offline' }));
      setTimeout(connectWS, 3000);
    };

    ws.current.onerror = (err) => {
      console.error("WebSocket error:", err);
    };

    ws.current.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      handleWSMessage(msg);
    };
  };

  const handleWSMessage = (msg) => {
    console.log("WS Event:", msg);

    if (msg.session_id && currentSessionIdRef.current && msg.session_id !== currentSessionIdRef.current) {
      return;
    }

    if (msg.type === "notification") {
      setActiveNotifications(prev => {
        if (prev.some(n => n.id === msg.data.id)) return prev;
        return [...prev, msg.data];
      });
    }

    else if (msg.type === "status_change") {
      setSessionStatus(msg.status);
    }

    else if (msg.type === "agent_event") {
      const { event_type, payload } = msg;

      if (event_type === "turn_start") {
        setSessionStatus('thinking');
      }

      else if (event_type === "api_key_changing") {
        setTimeline(prev => [...prev, {
          id: 'api-changing-' + Date.now() + Math.random(),
          type: 'api_status',
          status: 'api_key_changing',
          payload: payload,
          time: new Date()
        }]);
      }

      else if (event_type === "api_key_changed") {
        setActiveKeyDisplay(payload.new_key || '');
        setTimeline(prev => [...prev, {
          id: 'api-changed-' + Date.now() + Math.random(),
          type: 'api_status',
          status: 'api_key_changed',
          payload: payload,
          time: new Date()
        }]);
      }
      else if (event_type === "rate_limit_retry") {
        setTimeline(prev => {
          const filtered = prev.filter(item => item.status !== 'rate_limit_retry');
          return [...filtered, {
            id: 'api-retry-active',
            type: 'api_status',
            status: 'rate_limit_retry',
            payload: payload,
            time: new Date()
          }];
        });
      }

      else if (event_type === "llm_deadline_retry") {
        const newText = `The AI provider timed out. Retrying now (${payload.attempt}/${payload.max_attempts}).`;
        setTimeline(prev => {
          return [...prev, {
            id: 'provider-' + Date.now() + Math.random(),
            type: 'agent_result',
            status: 'info',
            text: newText,
            time: new Date()
          }];
        });
      }

      else if (event_type === "llm_request_error") {
        if (payload.will_retry) {
          return; // Skip showing the red error box if it's going to retry
        }
        setTimeline(prev => [...prev, {
          id: 'provider-error-' + Date.now() + Math.random(),
          type: 'agent_result',
          status: 'provider_error',
          text: payload.exact_error,
          details: payload,
          time: new Date()
        }]);
      }

      else if (event_type === "llm_model_failover") {
        setTimeline(prev => [...prev, {
          id: 'model-failover-' + Date.now() + Math.random(),
          type: 'agent_result',
          status: 'info',
          text: `Provider route failed. Switching model from ${payload.from_model} to ${payload.to_model}.`,
          time: new Date()
        }]);
      }

      else if (event_type === "thought") {
        setTimeline(prev => {
          let updatedPrev = prev.map(item => item.status === 'rate_limit_retry' ? { ...item, isCompleted: true } : item);
          const last = updatedPrev[updatedPrev.length - 1];
          if (last && last.type === 'thought' && last.partial) {
            const updated = [...updatedPrev];
            updated[updated.length - 1] = {
              ...last,
              text: payload.text
            };
            return updated;
          } else {
            return [...updatedPrev, {
              id: 'thought-' + Date.now(),
              type: 'thought',
              text: payload.text,
              partial: true,
              time: new Date()
            }];
          }
        });
      }

      else if (event_type === "tool_call") {
        setTimeline(prev => {
          let updatedPrev = prev.map(item => item.status === 'rate_limit_retry' ? { ...item, isCompleted: true } : item);
          return [
            ...updatedPrev,
            {
              id: 'tool-' + Date.now(),
              type: 'tool_call',
              name: payload.name,
              args: payload.args,
              status: 'running',
              time: new Date()
            }
          ];
        });
        setConsoleLogs(prev => [...prev, {
          type: 'action',
          text: `Calling: ${payload.name} (${JSON.stringify(payload.args)})`,
          time: new Date()
        }]);

        // Auto focus overlay app if calendar, vault or todo tools called
        if (payload.name.includes('calendar')) {
          openAppWindow('calendar');
        } else if (payload.name.includes('vault')) {
          openAppWindow('vault');
        } else if (payload.name.includes('todo')) {
          openAppWindow('todo');
        }
      }

      else if (event_type === "tool_result") {
        setTimeline(prev => {
          const updated = [...prev];
          for (let i = updated.length - 1; i >= 0; i--) {
            if (updated[i].type === 'tool_call' && updated[i].name === payload.name && updated[i].status === 'running') {
              updated[i] = {
                ...updated[i],
                status: 'succeeded',
                output: payload.output
              };

              if (activePanel === 'workspace' && openFile && (payload.name === 'write_file' || payload.name === 'write_scratchpad')) {
                fetchWorkspaceFile(openFile.path, openFile.type);
              }
              break;
            }
          }
          return updated;
        });
        setConsoleLogs(prev => [...prev, {
          type: 'result',
          text: `Output (${payload.name}): ${payload.output}`,
          time: new Date()
        }]);

        // Refresh database entries inside windows
        if (payload.name.includes('calendar')) fetchCalendar();
        if (payload.name.includes('todo')) fetchMemories(); // todo list states learn semantic
      }
    }

    else if (msg.type === "approval_required") {
      setSessionStatus('awaiting_approval');
      setApprovalRequest({
        approval_id: msg.approval_id,
        task_id: msg.task_id,
        session_id: msg.session_id
      });
    }

    else if (msg.type === "agent_completed") {
      setSessionStatus('completed');
      setApprovalRequest(null);

      setTimeline(prev => {
        let clean = prev.map(m => m.status === 'rate_limit_retry' ? { ...m, isCompleted: true } : m);
        clean = clean.map(m => m.partial ? { ...m, partial: false } : m);
        return [...clean, {
          id: 'result-' + Date.now(),
          type: 'agent_result',
          text: msg.result.text || "Done.",
          inline_cards: msg.inline_cards || {},
          time: new Date()
        }];
      });

      fetchCalendar();
      fetchReminders();
      fetchMemories();
      fetchScratchpad();
    }

    else if (msg.type === "agent_error") {
      setSessionStatus('error');
      setTimeline(prev => [...prev, {
        id: 'error-' + Date.now(),
        type: 'agent_result',
        status: 'error',
        text: msg.error,
        summary: msg.summary,
        details: msg.details,
        time: new Date()
      }]);
    }

    else if (msg.type === "chat_accepted") {
      setSessionStatus(msg.state === 'started' ? 'thinking' : 'queued');
    }

    else if (msg.type === "session_cancel_requested") {
      setSessionStatus('cancelling');
      setTimeline(prev => [...prev, {
        id: 'cancel-request-' + Date.now(),
        type: 'agent_result',
        status: 'info',
        text: msg.message,
        time: new Date()
      }]);
    }

    else if (msg.type === "session_cancelled") {
      setSessionStatus('idle');
      setTimeline(prev => [...prev, {
        id: 'cancel-' + Date.now(),
        type: 'agent_result',
        status: 'cancelled',
        text: "Execution was stopped/cancelled.",
        time: new Date()
      }]);
    }
  };

  // REST API calls

  async function fetchSessions() {
    try {
      const res = await fetch(`${apiHost}/api/sessions`);
      const data = await res.json();
      setSessions(data);
      if (data.length > 0) {
        selectSession(data[0].session_id);
      }
    } catch (e) {
      console.error(e);
    }
  };

  const selectSession = async (sid) => {
    setCurrentSessionId(sid);
    setTimeline([]);
    setConsoleLogs([]);
    setCardHeights({});
    setSessionStatus('idle');
    try {
      const res = await fetch(`${apiHost}/api/sessions/${sid}`);
      const data = await res.json();
      setSessionGoal(data.session.goal);
      setSessionStatus(data.session.status);
      setActiveKeyDisplay(data.session.active_key || '');

      const list = [];

      data.tasks.forEach(t => {
        if (t.details) {
          list.push({
            id: t.task_id,
            type: 'user_prompt',
            text: t.details,
            time: new Date(t.created_at ? t.created_at * 1000 : t.updated_at * 1000)
          });
        }
        if (t.result && t.result.text) {
          list.push({
            id: `${t.task_id}-result`,
            type: 'agent_result',
            text: t.result.text,
            inline_cards: t.result.inline_cards || {},
            time: new Date(t.updated_at * 1000)
          });
        } else if (t.status === 'error' || t.status === 'failed') {
          list.push({
            id: `${t.task_id}-fail`,
            type: 'agent_result',
            status: 'error',
            text: `Execution Failed: ${t.title}`,
            time: new Date(t.updated_at * 1000)
          });
        }
      });

      if (data.history && data.history.events) {
        // Filter out redundant consecutive rate_limit_retry events
        const filteredEvents = [];
        data.history.events.forEach((e, idx) => {
          if (e.type === 'rate_limit_retry') {
            const nextE = data.history.events[idx + 1];
            if (nextE && nextE.type === 'rate_limit_retry') return;
          }
          filteredEvents.push(e);
        });

        filteredEvents.forEach(e => {
          if (e.type === 'thought') {
            list.push({
              id: e.created_at + Math.random(),
              type: 'thought',
              text: e.payload.text,
              time: new Date(e.created_at * 1000)
            });
          } else if (e.type === 'api_key_changing' || e.type === 'api_key_changed' || e.type === 'rate_limit_retry') {
            list.push({
              id: e.created_at + Math.random(),
              type: 'api_status',
              status: e.type,
              payload: e.payload,
              isCompleted: true,
              time: new Date(e.created_at * 1000)
            });
          } else if (e.type === 'llm_deadline_retry') {
            list.push({
              id: e.created_at + Math.random(),
              type: 'agent_result',
              status: 'info',
              text: `The AI provider timed out. Retrying now (${e.payload.attempt}/${e.payload.max_attempts}).`,
              time: new Date(e.created_at * 1000)
            });
          } else if (e.type === 'llm_request_error') {
            if (e.payload && e.payload.will_retry) {
              // Skip showing the red error box if it was a retryable error
            } else {
              list.push({
                id: e.created_at + Math.random(),
                type: 'agent_result',
                status: 'provider_error',
                text: e.payload.exact_error,
                details: e.payload,
                time: new Date(e.created_at * 1000)
              });
            }
          } else if (e.type === 'llm_model_failover') {
            list.push({
              id: e.created_at + Math.random(),
              type: 'agent_result',
              status: 'info',
              text: `Provider route failed. Switching model from ${e.payload.from_model} to ${e.payload.to_model}.`,
              time: new Date(e.created_at * 1000)
            });
          } else if (e.type === 'execution_error') {
            list.push({
              id: e.created_at + Math.random(),
              type: 'agent_result',
              status: 'error',
              text: e.payload.message,
              details: e.payload.details,
              time: new Date(e.created_at * 1000)
            });
          }
        });
      }

      if (data.history && data.history.tool_calls) {
        data.history.tool_calls.forEach(tc => {
          list.push({
            id: tc.tool_call_id,
            type: 'tool_call',
            name: tc.tool_name,
            args: tc.args,
            status: tc.status,
            output: tc.output,
            time: new Date(tc.started_at * 1000)
          });
        });
      }

      list.sort((a, b) => a.time - b.time);
      setTimeline(list);

      if (data.history && data.history.tool_calls) {
        const logs = [];
        data.history.tool_calls.forEach(tc => {
          logs.push({
            type: 'action',
            text: `Calling: ${tc.tool_name} (${JSON.stringify(tc.args)})`,
            time: new Date(tc.started_at * 1000)
          });
          if (tc.status !== 'running') {
            logs.push({
              type: 'result',
              text: `Output (${tc.tool_name}): ${JSON.stringify(tc.output)}`,
              time: new Date((tc.finished_at || tc.started_at) * 1000)
            });
          }
        });
        setConsoleLogs(logs);
      }
    } catch (e) {
      console.error(e);
    }
  };

  const createNewSession = async () => {
    if (!inputMessage.trim()) return;
    const goal = inputMessage;
    setInputMessage('');
    setTimeline([{ id: 'init', type: 'user_prompt', text: goal, time: new Date() }]);
    setCardHeights({});
    setSessionStatus('thinking');

    try {
      const res = await fetch(`${apiHost}/api/sessions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ goal })
      });
      const data = await res.json();
      setCurrentSessionId(data.session_id);
      fetchSessions();
    } catch (e) {
      setSessionStatus('error');
      console.error(e);
    }
  };

  const sendChatMessage = () => {
    if (!inputMessage.trim() || !currentSessionId) return;
    const text = inputMessage;
    setInputMessage('');

    setTimeline(prev => [...prev, { id: Date.now(), type: 'user_prompt', text, time: new Date() }]);
    setSessionStatus('thinking');

    if (ws.current && ws.current.readyState === WebSocket.OPEN) {
      ws.current.send(JSON.stringify({
        action: "chat",
        session_id: currentSessionId,
        text: text
      }));
    }
  };

  async function fetchSysInfo() {
    try {
      const res = await fetch(`${apiHost}/api/sys-info`);
      const data = await res.json();
      setSysInfo(data);
    } catch (e) {
      console.error(e);
    }
  };

  async function fetchScratchpad() {
    try {
      const res = await fetch(`${apiHost}/api/scratchpad`);
      const data = await res.json();
      setScratchpadContent(data.content);
      if (!scratchpadOriginal) {
        setScratchpadOriginal(data.content);
      }
      setScratchpadSaved(true);
    } catch (e) {
      console.error(e);
    }
  };

  const saveScratchpad = async () => {
    try {
      await fetch(`${apiHost}/api/scratchpad`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: scratchpadContent })
      });
      setScratchpadOriginal(scratchpadContent);
      setScratchpadSaved(true);
      showWorkspaceBanner('success', 'Scratchpad saved successfully.');
    } catch (e) {
      console.error(e);
      showWorkspaceBanner('error', 'Failed to save scratchpad.');
    }
  };

  async function fetchCalendar() {
    try {
      const res = await fetch(`${apiHost}/api/calendar`);
      const data = await res.json();
      setCalendarEvents(data);
    } catch (e) {
      console.error(e);
    }
  };

  const addCalendarEvent = async () => {
    if (!newEvent.title.trim()) return;
    try {
      const res = await fetch(`${apiHost}/api/calendar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: newEvent.title,
          category: newEvent.category,
          importance: newEvent.importance,
          start_year: newEvent.year,
          start_month: newEvent.month,
          start_day: newEvent.day,
          start_hour: newEvent.hour,
          start_minute: newEvent.minute,
          location: newEvent.location,
          description: newEvent.description
        })
      });
      if (res.status === 200) {
        fetchCalendar();
        setShowAddEventModal(false);
        setNewEvent({ title: '', category: 'meeting', importance: 'medium', year: 2026, month: 6, day: 9, hour: 10, minute: 0, location: '', description: '' });
      }
    } catch (e) {
      console.error(e);
    }
  };

  async function fetchReminders() {
    try {
      const res = await fetch(`${apiHost}/api/reminders`);
      const data = await res.json();
      setReminders(data);
    } catch (e) {
      console.error(e);
    }
  };

  async function fetchMemories() {
    try {
      const res = await fetch(`${apiHost}/api/memories${currentSessionId ? `?session_id=${currentSessionId}` : ''}`);
      const data = await res.json();
      setMemories(data);
    } catch (e) {
      console.error(e);
    }
  };

  const addTodoItem = async () => {
    if (!newTodoItem.text.trim()) return;
    const content = `[Todo / ${newTodoItem.category}] ${newTodoItem.text}`;
    try {
      const res = await fetch(`${apiHost}/api/memories`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          content,
          memory_type: 'semantic',
          session_id: currentSessionId || null
        })
      });
      if (res.status === 200) {
        fetchMemories();
        setNewTodoItem({ text: '', category: 'work' });
      }
    } catch (e) {
      console.error("Failed to add todo", e);
    }
  };

  const checkTodoItem = async (factId) => {
    try {
      const res = await fetch(`${apiHost}/api/memories/${factId}`, {
        method: 'DELETE'
      });
      if (res.status === 200) {
        fetchMemories();
      }
    } catch (e) {
      console.error("Failed to delete memory", e);
    }
  };

  const stopSessionExecution = () => {
    if (!currentSessionId) return;
    if (ws.current && ws.current.readyState === WebSocket.OPEN) {
      ws.current.send(JSON.stringify({
        action: "cancel",
        session_id: currentSessionId
      }));
    }
  };

  // Secure Vault REST triggers
  async function checkVaultLockStatus() {
    try {
      const res = await fetch(`${apiHost}/api/vault/status`);
      const data = await res.json();
      setVaultUnlocked(!data.locked);
      if (!data.locked) {
        fetchVaultEntries();
      }
    } catch (e) {
      console.error(e);
    }
  };

  const handleVaultUnlock = async () => {
    if (!vaultPinInput.trim()) return;
    try {
      const res = await fetch(`${apiHost}/api/vault/unlock`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pin: vaultPinInput })
      });
      const data = await res.json();
      if (data.success) {
        setVaultUnlocked(true);
        setVaultPinInput('');
        setVaultStatusMsg('');
        fetchVaultEntries();
      } else {
        setVaultStatusMsg(data.error || 'Unlock failed');
      }
    } catch (e) {
      console.error(e);
      setVaultStatusMsg('Connection error');
    }
  };

  const handleVaultLock = async () => {
    try {
      await fetch(`${apiHost}/api/vault/lock`, { method: 'POST' });
      setVaultUnlocked(false);
      setVaultEntries([]);
      setSelectedEntry(null);
    } catch (e) {
      console.error(e);
    }
  };

  async function fetchVaultEntries() {
    try {
      const res = await fetch(`${apiHost}/api/vault/entries`);
      const data = await res.json();
      if (data.success) {
        setVaultEntries(data.entries);
      }
    } catch (e) {
      console.error(e);
    }
  };

  const viewVaultEntryDetail = async (entryId) => {
    try {
      const res = await fetch(`${apiHost}/api/vault/entries/${entryId}`);
      const data = await res.json();
      if (data.success) {
        setSelectedEntry(data);
      }
    } catch (e) {
      console.error(e);
    }
  };

  const addVaultEntry = async () => {
    if (!newEntry.name.trim() || !newEntry.platform.trim()) return;
    try {
      const res = await fetch(`${apiHost}/api/vault/entries`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newEntry)
      });
      const data = await res.json();
      if (data.success) {
        fetchVaultEntries();
        setShowAddEntryModal(false);
        setNewEntry({ name: '', category: 'work', platform: '', email: '', username: '', password: '', recovery_email: '', phone_number: '', notes: '', has_2fa: false });
      }
    } catch (e) {
      console.error(e);
    }
  };

  const deleteVaultEntry = async (entryId) => {
    try {
      await fetch(`${apiHost}/api/vault/entries/${entryId}`, { method: 'DELETE' });
      setSelectedEntry(null);
      fetchVaultEntries();
    } catch (e) {
      console.error(e);
    }
  };

  // Workspace File side panel helpers
  const fetchWorkspaceFile = async (path, type = 'file') => {
    setWorkspaceMessage({ type: '', text: '' });
    if (type === 'scratchpad') {
      await fetchScratchpad();
      setOpenFile({
        path: 'scratchpad.md',
        content: scratchpadContent,
        original: scratchpadOriginal,
        title: 'Scratchpad (Sync memory)',
        type: 'scratchpad'
      });
      setActivePanel('workspace');
      return;
    }

    try {
      const res = await fetch(`${apiHost}/api/files?path=${encodeURIComponent(path)}`);
      if (res.status === 200) {
        const data = await res.json();
        setOpenFile({
          path: path,
          content: data.content,
          original: data.content,
          title: path.split('/').pop(),
          type: 'file'
        });
        setActivePanel('workspace');
      } else {
        const errorData = await res.json();
        setOpenFile({
          path: path,
          content: `// Error loading file: ${errorData.detail || 'File not found'}\n// You can create this file by typing here and clicking Save.`,
          original: '',
          title: path.split('/').pop(),
          type: 'file',
          error: errorData.detail || 'File not found'
        });
        setActivePanel('workspace');
      }
    } catch (e) {
      console.error(e);
      setOpenFile({
        path: path,
        content: `// Connection error loading file: ${e.message}`,
        original: '',
        title: path.split('/').pop(),
        type: 'file',
        error: e.message
      });
      setActivePanel('workspace');
    }
  };

  const saveWorkspaceFile = async () => {
    if (!openFile) return;
    if (openFile.type === 'scratchpad') {
      await saveScratchpad();
      return;
    }

    try {
      const res = await fetch(`${apiHost}/api/files?path=${encodeURIComponent(openFile.path)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: openFile.content })
      });
      if (res.status === 200) {
        setOpenFile(prev => ({ ...prev, original: prev.content }));
        showWorkspaceBanner('success', 'File saved successfully.');
      } else {
        showWorkspaceBanner('error', 'Failed to save file.');
      }
    } catch (e) {
      console.error(e);
      showWorkspaceBanner('error', `Save error: ${e.message}`);
    }
  };

  const showWorkspaceBanner = (type, text) => {
    setWorkspaceMessage({ type, text });
    setTimeout(() => {
      setWorkspaceMessage({ type: '', text: '' });
    }, 4000);
  };

  const handleWorkspaceTextChange = (newVal) => {
    setOpenFile(prev => ({ ...prev, content: newVal }));
    if (openFile.type === 'scratchpad') {
      setScratchpadContent(newVal);
      setScratchpadSaved(false);
    }
  };

  const toggleExpandToolCall = (id) => {
    setExpandedToolCallIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  };

  const handleApproval = (allow) => {
    if (!approvalRequest) return;
    if (ws.current && ws.current.readyState === WebSocket.OPEN) {
      ws.current.send(JSON.stringify({
        action: "approve",
        approval_id: approvalRequest.approval_id,
        session_id: approvalRequest.session_id,
        allow: allow
      }));
    }
    setApprovalRequest(null);
    setSessionStatus('thinking');
  };

  const handleNotificationResponse = (notifId, action, snoozeMins = null) => {
    if (ws.current && ws.current.readyState === WebSocket.OPEN) {
      ws.current.send(JSON.stringify({
        action: "notification_response",
        notification_id: notifId,
        response: action,
        snooze_minutes: snoozeMins
      }));
    }
    setActiveNotifications(prev => prev.filter(n => n.id !== notifId));
    setShowSnoozeId(null);
    setShowRescheduleId(null);
  };

  const executeReschedule = async (notifId, eventId) => {
    if (!rescheduleTime) return;
    const dateObj = new Date(rescheduleTime);
    try {
      await fetch(`${apiHost}/api/calendar/${eventId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          start_year: dateObj.getFullYear(),
          start_month: dateObj.getMonth() + 1,
          start_day: dateObj.getDate(),
          start_hour: dateObj.getHours(),
          start_minute: dateObj.getMinutes()
        })
      });
      handleNotificationResponse(notifId, 'dismiss');
      fetchCalendar();
    } catch (e) {
      console.error(e);
    }
  };

  // Safe formatting helpers
  const tryFormatJSON = (val) => {
    if (!val) return '';
    try {
      const parsed = typeof val === 'string' ? JSON.parse(val) : val;
      return JSON.stringify(parsed, null, 2);
    } catch {
      return String(val);
    }
  };

  const renderSearchOutput = (output) => {
    let resultObj = null;
    try {
      resultObj = typeof output === 'string' ? JSON.parse(output) : output;
    } catch {
      return <div style={{ fontSize: '0.85em', color: 'var(--text-secondary)' }}>{String(output)}</div>;
    }

    if (resultObj && resultObj.result) {
      resultObj = resultObj.result;
    }

    if (Array.isArray(resultObj)) {
      return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '6px' }}>
          {resultObj.slice(0, 10).map((r, i) => (
            <div key={i} className="glass-card" style={{ padding: '8px', fontSize: '0.85em' }}>
              <div style={{ fontWeight: '600', color: 'var(--accent-color)', marginBottom: '2px' }}>
                <a href={r.url || r.link} target="_blank" rel="noreferrer" style={{ color: 'inherit', textDecoration: 'none' }}>
                  {r.title || r.name || 'Search Result'}
                </a>
              </div>
              <div style={{ color: 'var(--text-secondary)', fontSize: '0.9em' }}>{r.snippet || r.text || r.content}</div>
              {r.url && <div style={{ fontSize: '0.8em', color: 'var(--text-muted)', marginTop: '2px', wordBreak: 'break-all' }}>{r.url}</div>}
            </div>
          ))}
        </div>
      );
    }

    return <pre style={{ fontSize: '0.8em', background: '#020204', padding: '8px', borderRadius: '4px' }}>{JSON.stringify(resultObj, null, 2)}</pre>;
  };

  // Dock toggles
  const toggleAppWindow = (winName) => {
    setWindows(prev => {
      const win = prev[winName];
      if (!win.open) {
        bringToFront(winName);
        return {
          ...prev,
          [winName]: { ...win, open: true, minimized: false }
        };
      } else {
        if (win.minimized) {
          bringToFront(winName);
          return {
            ...prev,
            [winName]: { ...win, minimized: false }
          };
        } else {
          return {
            ...prev,
            [winName]: { ...win, minimized: true }
          };
        }
      }
    });
  };

  const openAppWindow = (winName) => {
    setWindows(prev => {
      bringToFront(winName);
      return {
        ...prev,
        [winName]: { ...prev[winName], open: true, minimized: false }
      };
    });
  };

  // Custom rendering logic for all 50+ tool categories
  const renderToolCall = (tc) => {
    const isExpanded = expandedToolCallIds.has(tc.id);
    const argsStr = JSON.stringify(tc.args || {});
    const name = tc.name;

    if (name === 'render_card') {
      const title = tc.args.title || 'custom_card';
      const cardWidth = tc.args.width || 'md';
      const rowSpanStyle = tc._rowSpanStyle || {};
      const rawCode = tc.args.widget_code || (tc.output && tc.output.widget_code) || '';

      // Guardrail: size check
      const codeLimitBytes = 25 * 1024; // 25KB
      const sizeExceeded = rawCode.length > codeLimitBytes;
      const cleanCode = sizeExceeded ? rawCode.slice(0, codeLimitBytes) + "<!-- SIZE EXCEEDED -->" : rawCode;

      const getThemeVal = (varName, defaultVal) => {
        const val = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
        return val || defaultVal;
      };

      const bg = getThemeVal('--bg-primary', '#0b0b0e');
      const bgSecondary = getThemeVal('--bg-secondary', '#141419');
      const textPrimary = getThemeVal('--text-primary', '#ffffff');
      const textSecondary = getThemeVal('--text-secondary', '#9ca3af');
      const accent = getThemeVal('--accent-color', '#aa3bff');
      const success = getThemeVal('--status-running', '#34d399');
      const warning = getThemeVal('--status-approval', '#fbbf24');
      const danger = getThemeVal('--status-error', '#f87171');
      const radiusSm = getThemeVal('--border-radius-sm', '4px');
      const radiusMd = getThemeVal('--border-radius-md', '8px');
      const radiusLg = getThemeVal('--border-radius-lg', '12px');

      const themeRootStyles = `
        :root {
          --bg: ${bg};
          --bg-secondary: ${bgSecondary};
          --text-primary: ${textPrimary};
          --text-secondary: ${textSecondary};
          --accent: ${accent};
          --success: ${success};
          --warning: ${warning};
          --danger: ${danger};
          --radius-sm: ${radiusSm};
          --radius-md: ${radiusMd};
          --radius-lg: ${radiusLg};
        }
        body {
          margin: 0;
          padding: 0;
          background: transparent;
          color: var(--text-primary);
          overflow: hidden;
        }
      `;

      const cspMeta = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; script-src 'self' 'unsafe-inline'; font-src 'self' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; img-src 'self' data: https:;">`;

      const srcdoc = `
        <!DOCTYPE html>
        <html>
        <head>
          ${cspMeta}
          <style>
            ${themeRootStyles}
            html, body {
              height: 100%;
            }
            #card-content-wrapper-${tc.id} {
              min-height: 100%;
              display: flex;
              flex-direction: column;
            }
            /* Force the inner LLM generated div to stretch its background */
            #card-content-wrapper-${tc.id} > div {
              flex: 1;
              box-sizing: border-box;
            }
          </style>
          <script>
            window.addEventListener('load', () => {
              const wrapper = document.getElementById('card-content-wrapper-${tc.id}');
              if (!wrapper) return;
              
              const sendHeight = () => {
                const width = wrapper.offsetWidth;
                if (width === 0) return; // Ignore zero width during layout/mount
                
                // To get the true intrinsic height without the stretch applied by the iframe's forced height,
                // we create a hidden, absolutely positioned clone that is allowed to size to its content naturally.
                const clone = wrapper.cloneNode(true);
                clone.id = 'clone-wrapper-${tc.id}';
                clone.style.position = 'absolute';
                clone.style.visibility = 'hidden';
                clone.style.minHeight = '0';
                clone.style.height = 'auto';
                clone.style.width = width + 'px';
                
                // Disable the flex stretch on the clone's inner child divs
                clone.querySelectorAll(':scope > div').forEach(child => {
                  child.style.flex = 'none';
                  child.style.height = 'auto';
                  child.style.minHeight = '0';
                });
                
                document.body.appendChild(clone);
                const intrinsicHeight = clone.offsetHeight;
                document.body.removeChild(clone);
                
                window.parent.postMessage({ type: 'iframe_resize', cardId: '${tc.id}', height: intrinsicHeight }, '*');
              };
              
              const observer = new ResizeObserver(sendHeight);
              observer.observe(wrapper);
              wrapper.querySelectorAll(':scope > div').forEach(child => {
                observer.observe(child);
              });
              sendHeight();
            });
          </script>
        </head>
        <body>
          <div id="card-content-wrapper-${tc.id}">
            ${cleanCode}
          </div>
        </body>
        </html>
      `;

      const forcedHeight = tc._forcedHeight || cardHeights[tc.id] || 50;

      return (
        <div className={`custom-card-wrapper custom-card-width-${cardWidth} animate-fade-in`} style={rowSpanStyle}>
          {sizeExceeded && (
            <div style={{ color: 'var(--status-error)', fontSize: '0.8em', marginBottom: '4px' }}>
              <ABIcon name="warning" size={12} /> Card size exceeded 25KB guardrail.
            </div>
          )}
          <iframe
            className="custom-card-iframe"
            sandbox="allow-scripts"
            srcDoc={srcdoc}
            style={{ width: '100%', height: `${forcedHeight}px`, border: 'none', overflow: 'hidden' }}
            title={title}
            data-card-id={tc.id}
          />
        </div>
      );
    }

    let category = 'pill';
    let icon = 'tool';

    if (name.includes('file') || name.includes('scratchpad') || name === 'python' || name === 'analyze') {
      category = 'workspace';
      icon = name.includes('file') ? 'file' : name.includes('scratchpad') ? 'edit' : 'python';
    } else if (name === 'web_search') {
      category = 'search';
      icon = 'search';
    } else if (name === 'run_terminal_command' || name === 'get_sys_info') {
      category = 'console';
      icon = 'terminal';
    } else if (name.includes('todo')) {
      icon = 'check';
    } else if (name.includes('time')) {
      icon = 'time';
    } else if (name.includes('calendar')) {
      icon = 'calendar';
    } else if (name.includes('reminder') || name.includes('notification')) {
      icon = 'bell';
    } else if (name.includes('vault')) {
      icon = 'lock';
    } else if (name.includes('memory') || name.includes('fact') || name.includes('profile')) {
      icon = 'brain';
    }

    const cleanName = name.replace('smart_notification_', 'notif_')
      .replace('calendar_', 'cal_')
      .replace('reminder_', 'rem_')
      .replace('vault_', 'vault_');

    const statusDot = (
      <span className={`tool-status-dot ${tc.status}`} />
    );

    if (category === 'workspace') {
      const filePath = tc.args.path || (name.includes('scratchpad') ? 'scratchpad.md' : 'workspace');
      return (
        <button
          className="tool-execution-pill"
          onClick={() => fetchWorkspaceFile(filePath, name.includes('scratchpad') ? 'scratchpad' : 'file')}
        >
          {statusDot}
          <ABIcon name={icon} size={13} style={{ opacity: 0.8 }} />
          <span style={{ fontWeight: '600', color: 'var(--text-primary)' }}>{cleanName}</span>
          <span style={{ opacity: 0.6 }}>({filePath.split('/').pop()})</span>
        </button>
      );
    }

    if (category === 'search') {
      return (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '4px', width: '100%' }}>
          <button className="tool-execution-pill" onClick={() => toggleExpandToolCall(tc.id)}>
            {statusDot}
            <ABIcon name={icon} size={13} style={{ opacity: 0.8 }} />
            <span style={{ fontWeight: '600', color: 'var(--text-primary)' }}>web_search</span>
            <span style={{ opacity: 0.6 }}>("{tc.args.query}")</span>
          </button>
          {isExpanded && tc.output && (
            <div style={{ width: '100%' }}>
              {renderSearchOutput(tc.output)}
            </div>
          )}
        </div>
      );
    }

    if (category === 'console') {
      const cmd = tc.args.command || '';
      return (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '4px', width: '100%' }}>
          <button className="tool-execution-pill" onClick={() => toggleExpandToolCall(tc.id)}>
            {statusDot}
            <ABIcon name={icon} size={13} style={{ opacity: 0.8 }} />
            <span style={{ fontWeight: '600', color: 'var(--text-primary)' }}>terminal</span>
            <span style={{ opacity: 0.6 }}>({cmd ? `"${cmd.slice(0, 25)}..."` : 'sys-info'})</span>
          </button>
          {isExpanded && (
            <pre className="inline-expander-box" style={{ color: '#d1d5db', backgroundColor: '#020204', border: '1px solid var(--border-color)', width: '100%' }}>
              {tc.output ? tryFormatJSON(tc.output) : "Executing command logs..."}
            </pre>
          )}
        </div>
      );
    }

    return (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '4px', width: '100%' }}>
        <button
          className="tool-execution-pill"
          onClick={() => {
            toggleExpandToolCall(tc.id);
            if (tc.name.includes('calendar')) openAppWindow('calendar');
            if (tc.name.includes('vault')) openAppWindow('vault');
            if (tc.name.includes('todo')) openAppWindow('todo');
          }}
        >
          {statusDot}
          <ABIcon name={icon} size={13} style={{ opacity: 0.8 }} />
          <span style={{ fontWeight: '600', color: 'var(--text-primary)' }}>{cleanName}</span>
        </button>
        {isExpanded && (
          <div className="inline-expander-box" style={{ fontSize: '0.85em', background: '#0e0e13', borderColor: 'var(--border-color)', color: 'var(--text-secondary)', width: '100%' }}>
            <div><strong>Arguments:</strong> <code style={{ color: 'var(--accent-color)' }}>{argsStr}</code></div>
            {tc.output && (
              <div style={{ marginTop: 'var(--space-xs)' }}>
                <strong>Output:</strong>
                <pre style={{ margin: '4px 0 0 0', whiteSpace: 'pre-wrap', fontFamily: 'var(--font-mono)', color: 'var(--text-primary)' }}>
                  {tryFormatJSON(tc.output)}
                </pre>
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  // Google Calendar Month Calculation Helper
  const getCalendarMonthCells = () => {
    const firstDayIdx = new Date(calYear, calMonth, 1).getDay();
    const prevMonthDays = new Date(calYear, calMonth, 0).getDate();
    const cells = [];

    // Prev month days
    for (let i = firstDayIdx - 1; i >= 0; i--) {
      cells.push({ day: prevMonthDays - i, isCurrent: false, monthOffset: -1 });
    }
    // Current month days
    const daysInMonth = new Date(calYear, calMonth + 1, 0).getDate();
    for (let i = 1; i <= daysInMonth; i++) {
      cells.push({ day: i, isCurrent: true, monthOffset: 0 });
    }
    // Next month days
    const totalCells = 42;
    const nextDaysCount = totalCells - cells.length;
    for (let i = 1; i <= nextDaysCount; i++) {
      cells.push({ day: i, isCurrent: false, monthOffset: 1 });
    }
    return cells;
  };

  const getCalendarEventsForDay = (cell) => {
    let checkMonth = calMonth;
    let checkYear = calYear;

    if (cell.monthOffset === -1) {
      checkMonth = calMonth - 1;
      if (checkMonth < 0) {
        checkMonth = 11;
        checkYear = calYear - 1;
      }
    } else if (cell.monthOffset === 1) {
      checkMonth = calMonth + 1;
      if (checkMonth > 11) {
        checkMonth = 0;
        checkYear = calYear + 1;
      }
    }

    return calendarEvents.filter(e => {
      const date = new Date(e.start);
      return date.getFullYear() === checkYear && date.getMonth() === checkMonth && date.getDate() === cell.day;
    });
  };

  const handleCalNextMonth = () => {
    setCalMonth(prev => {
      if (prev === 11) {
        setCalYear(y => y + 1);
        return 0;
      }
      return prev + 1;
    });
  };

  const handleCalPrevMonth = () => {
    setCalMonth(prev => {
      if (prev === 0) {
        setCalYear(y => y - 1);
        return 11;
      }
      return prev - 1;
    });
  };

  // OS Window Builder
  const renderOSWindow = (winName, title, icon, content) => {
    const win = windows[winName];
    if (!win.open || win.minimized) return null;

    const style = win.maximized ? {
      position: 'fixed',
      top: '0px',
      left: '0px',
      width: '100vw',
      height: '100vh',
      zIndex: 2000,
      borderRadius: '0px',
      border: 'none'
    } : {
      position: 'absolute',
      top: `${win.y}px`,
      left: `${win.x}px`,
      width: `${win.width}px`,
      height: `${win.height}px`,
      zIndex: win.zIndex
    };

    return (
      <div
        className={`os-window ${activeDragWindow === winName ? 'dragging' : ''} ${maxZIndex === win.zIndex ? 'focused' : ''}`}
        style={style}
        onMouseDown={() => bringToFront(winName)}
      >
        <div
          className="os-window-header"
          onMouseDown={(e) => handleWindowHeaderMouseDown(e, winName)}
        >
          <div className="os-window-dots">
            <span className="os-window-dot red" onClick={(e) => { e.stopPropagation(); setWindows(prev => ({ ...prev, [winName]: { ...prev[winName], open: false, minimized: false } })); }}></span>
            <span className="os-window-dot yellow" onClick={(e) => { e.stopPropagation(); setWindows(prev => ({ ...prev, [winName]: { ...prev[winName], minimized: true } })); }}></span>
            <span className="os-window-dot green" onClick={(e) => { e.stopPropagation(); setWindows(prev => ({ ...prev, [winName]: { ...prev[winName], maximized: !win.maximized } })); }}></span>
          </div>
          <div className="os-window-title" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '6px' }}>
            <ABIcon name={icon} size={14} style={{ opacity: 0.9 }} />
            {title}
          </div>
        </div>
        <div className="os-window-content">
          {content}
        </div>
      </div>
    );
  };

  // Circle Meter calculation
  const getStrokeDashOffset = (percent, radius = 7) => {
    const circumference = 2 * Math.PI * radius;
    return circumference - (percent / 100) * circumference;
  };

  return (
    <div className="os-desktop-canvas">

      {/* OS Top Status Menu Bar */}
      <header className="os-menu-bar">
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span style={{
            height: '6px',
            width: '6px',
            borderRadius: '50%',
            backgroundColor:
              sessionStatus === 'thinking' ? 'var(--status-thinking)' :
                sessionStatus === 'running' ? 'var(--status-running)' :
                  sessionStatus === 'awaiting_approval' ? 'var(--status-approval)' :
                    sessionStatus === 'error' ? 'var(--status-error)' : 'var(--status-idle)',
            display: 'inline-block',
            boxShadow:
              sessionStatus === 'thinking' ? '0 0 6px var(--status-thinking)' :
                sessionStatus === 'running' ? '0 0 6px var(--status-running)' : 'none',
            marginRight: '4px'
          }}></span>
          <span style={{
            fontWeight: '600',
            color: 'var(--text-primary)',
            textTransform: 'uppercase',
            letterSpacing: '1.5px',
            fontSize: '0.85em',
            fontFamily: 'var(--font-sans)'
          }}>
            AGENT BLACK
          </span>
        </div>

        <div style={{ color: 'var(--text-secondary)', fontSize: '0.9em', letterSpacing: '0.5px' }}>
          <span>{formatSystemTime(systemTime)}</span>
        </div>
      </header>

      {/* OS DESKTOP CONTAINER */}
      <main style={{ flex: 1, display: 'flex', overflow: 'hidden', minHeight: 0, position: 'relative' }}>

        {/* Left Vertical Sidebar Stripe */}
        <aside className="os-sidebar-stripe">
          {/* Toggle App 1: Calendar */}
          <div
            className={`os-sidebar-item ${windows.calendar.open && !windows.calendar.minimized ? 'active' : ''}`}
            onClick={() => toggleAppWindow('calendar')}
          >
            <ABIcon name="calendar" size={18} style={{ opacity: 0.8 }} />
            {windows.calendar.open && <span className="os-sidebar-item-dot"></span>}
            <div className="os-sidebar-tooltip">Calendar.app</div>
          </div>

          {/* Toggle App 2: Vault */}
          <div
            className={`os-sidebar-item ${windows.vault.open && !windows.vault.minimized ? 'active' : ''}`}
            onClick={() => toggleAppWindow('vault')}
          >
            <ABIcon name="lock" size={18} style={{ opacity: 0.8 }} />
            {windows.vault.open && <span className="os-sidebar-item-dot"></span>}
            <div className="os-sidebar-tooltip">Vault.app</div>
          </div>

          {/* Toggle App 3: Todo */}
          <div
            className={`os-sidebar-item ${windows.todo.open && !windows.todo.minimized ? 'active' : ''}`}
            onClick={() => toggleAppWindow('todo')}
          >
            <ABIcon name="check" size={18} style={{ opacity: 0.8 }} />
            {windows.todo.open && <span className="os-sidebar-item-dot"></span>}
            <div className="os-sidebar-tooltip">Todo.app</div>
          </div>
        </aside>

        {/* Workspace desktop content area */}
        <div style={{ flex: 1, display: 'flex', overflow: 'hidden', minHeight: 0, position: 'relative' }}>

          {/* CHAT widget (Fullscreen backdrop) */}
          <section
            style={{
              flex: activePanel ? 45 : 100,
              display: 'flex',
              flexDirection: 'column',
              overflow: 'hidden',
              minHeight: 0,
              transition: 'all var(--transition-normal)',
              zIndex: 5,
              position: 'relative'
            }}
          >
            {/* Active Alert Banner */}
            {activeNotifications.length > 0 && (
              <div style={{ padding: 'var(--space-sm)', borderBottom: '1px solid var(--border-color)', display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)', background: 'rgba(234, 179, 8, 0.03)' }}>
                {activeNotifications.map(n => (
                  <div key={n.id} className="glass-card animate-slide-in" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)', borderLeft: '3px solid var(--status-approval)', width: '100%', maxWidth: '1100px', margin: '0 auto' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.85em', color: 'var(--text-secondary)' }}>
                      <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <ABIcon name="bell" size={13} style={{ color: 'var(--status-approval)' }} /> {n.type.toUpperCase()} ALERT
                      </span>
                      <span>Active</span>
                    </div>
                    <div style={{ fontSize: '0.9em', color: 'var(--text-primary)' }}>{n.message}</div>

                    <div style={{ display: 'flex', gap: 'var(--space-sm)', flexWrap: 'wrap' }}>
                      <button onClick={() => handleNotificationResponse(n.id, 'accept')} className="btn btn-primary" style={{ padding: '4px 10px', fontSize: '0.8em' }}>Accept</button>
                      <button onClick={() => handleNotificationResponse(n.id, 'dismiss')} className="btn" style={{ padding: '4px 10px', fontSize: '0.8em' }}>Dismiss</button>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Stepper Timeline Feed */}
            <div className="timeline-scroll-container">
              <div style={{ display: 'flex', flexDirection: 'column', width: '100%', maxWidth: '1100px', margin: '0 auto' }}>
                {timeline.length === 0 ? (
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.9em', textAlign: 'center', marginTop: 'var(--space-xl)', fontStyle: 'italic' }}>
                    Type an overall goal below to launch the lifelong run...
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', width: '100%' }}>
                    {(() => {
                      const processedTimeline = [];
                      let currentGroup = null;

                      timeline.forEach((item) => {
                        if (item.type === 'tool_call' || item.type === 'api_status') {
                          if (!currentGroup) {
                            currentGroup = {
                              id: 'group-' + item.id,
                              type: 'activity_group',
                              items: [item]
                            };
                            processedTimeline.push(currentGroup);
                          } else {
                            currentGroup.items.push(item);
                          }
                        } else {
                          currentGroup = null;
                          processedTimeline.push(item);
                        }
                      });

                      return processedTimeline.map((item) => {
                        if (item.type === 'user_prompt') {
                          return (
                            <div
                              key={item.id}
                              className="animate-slide-in mac-graphite-card user-prompt-card"
                              style={{
                                alignSelf: 'flex-end',
                                marginLeft: 'auto',
                                maxWidth: '85%',
                              }}
                            >
                              <div style={{ color: 'var(--text-primary)', whiteSpace: 'pre-wrap', lineHeight: 1.5 }}>{item.text}</div>
                            </div>
                          );
                        }

                        if (item.type === 'activity_group') {
                          return (
                            <React.Fragment key={item.id}>
                              <div
                                className="activity-divider"
                                style={{
                                  height: '1px',
                                  background: 'linear-gradient(90deg, transparent 0%, rgba(255, 255, 255, 0.08) 15%, rgba(255, 255, 255, 0.08) 85%, transparent 100%)',
                                  margin: '24px 0',
                                  width: '100%',
                                  flexShrink: 0
                                }}
                              />
                              <div className="timeline-activity-group" style={{ marginTop: 0, marginBottom: 0 }}>
                                {(() => {
                                  const groupedSubItems = [];
                                  let currentRateLimitGroup = null;
                                  let currentCardGroup = null;

                                  item.items.forEach((subItem) => {
                                    // render_card tool calls are now displayed inside the agent_result
                                    // chat bubble as inline cards — skip them in the activity group.
                                    if (subItem.type === 'tool_call' && subItem.name === 'render_card') {
                                      return;
                                    }
                                    if (subItem.type === 'tool_call') {
                                      currentCardGroup = null;
                                      currentRateLimitGroup = null;
                                      groupedSubItems.push(subItem);
                                    } else if (subItem.type === 'api_status') {
                                      currentCardGroup = null;
                                      if (subItem.status === 'rate_limit_retry') {
                                        if (!currentRateLimitGroup) {
                                          currentRateLimitGroup = {
                                            id: 'api-retry-group-' + subItem.id,
                                            type: 'api_status_group',
                                            items: [subItem]
                                          };
                                          groupedSubItems.push(currentRateLimitGroup);
                                        } else {
                                          currentRateLimitGroup.items.push(subItem);
                                        }
                                      } else {
                                        currentRateLimitGroup = null;
                                        groupedSubItems.push(subItem);
                                      }
                                    }
                                  });

                                  return groupedSubItems.map((subItem) => {
                                    if (subItem.type === 'card_group') {
                                      let groupStatus = 'succeeded';
                                      if (subItem.items.some(card => card.status === 'running')) {
                                        groupStatus = 'running';
                                      } else if (subItem.items.some(card => card.status === 'failed')) {
                                        groupStatus = 'failed';
                                      }

                                      // Compute equal span from row_total of first card.
                                      // Fallback: if row_total was not explicitly set (= 1 by default)
                                      // but the group has multiple cards, auto-distribute by card count.
                                      const firstCard = subItem.items[0];
                                      const explicitRowTotal = parseInt(
                                        (firstCard.args && firstCard.args.row_total) ||
                                        (firstCard.output && firstCard.output.row_total) || 1, 10
                                      );
                                      const effectiveRowTotal = Math.min(4, Math.max(1,
                                        (explicitRowTotal === 1 && subItem.items.length > 1)
                                          ? subItem.items.length   // auto-distribute by count
                                          : explicitRowTotal       // use explicitly set value
                                      ));
                                      const colSpan = Math.floor(12 / effectiveRowTotal);
                                      const rowSpanStyle = { gridColumn: `span ${colSpan}`, maxWidth: 'none' };

                                      // Calculate equal height for all cards in this visual row
                                      let rowMaxHeight = 50;
                                      subItem.items.forEach(card => {
                                        const h = cardHeights[card.id] || 50;
                                        if (h > rowMaxHeight) rowMaxHeight = h;
                                      });

                                      return (
                                        <div className={`timeline-activity-item animate-slide-in ${groupStatus}`} key={subItem.id}>
                                          <div className="custom-cards-row">
                                            {subItem.items.map(card => {
                                              const cardWithSpan = { 
                                                ...card, 
                                                _rowSpanStyle: rowSpanStyle,
                                                _forcedHeight: rowMaxHeight 
                                              };
                                              return (
                                                <React.Fragment key={card.id}>
                                                  {renderToolCall(cardWithSpan)}
                                                </React.Fragment>
                                              );
                                            })}
                                          </div>
                                        </div>
                                      );
                                    }
                                    if (subItem.type === 'tool_call') {
                                      return (
                                        <div className={`timeline-activity-item animate-slide-in ${subItem.status || ''}`} key={subItem.id}>
                                          {renderToolCall(subItem)}
                                        </div>
                                      );
                                    }
                                    if (subItem.type === 'api_status_group') {
                                      return (
                                        <div className="timeline-activity-item animate-slide-in" key={subItem.id}>
                                          <ApiStatusGroupCard group={subItem} />
                                        </div>
                                      );
                                    }
                                    if (subItem.type === 'api_status') {
                                      // Render key change events individually as normal timeline items
                                      return (
                                        <div className={`timeline-activity-item animate-slide-in ${subItem.status || ''}`} key={subItem.id}>
                                          <ApiStatusNode item={subItem} />
                                        </div>
                                      );
                                    }
                                    return null;
                                  });
                                })()}
                              </div>
                              <div
                                className="activity-divider"
                                style={{
                                  height: '1px',
                                  background: 'linear-gradient(90deg, transparent 0%, rgba(255, 255, 255, 0.08) 15%, rgba(255, 255, 255, 0.08) 85%, transparent 100%)',
                                  margin: '24px 0',
                                  width: '100%',
                                  flexShrink: 0
                                }}
                              />
                            </React.Fragment>
                          );
                        }

                        if (item.type === 'thought') {
                          return null; // hidden from display as per user request
                        }

                        if (item.type === 'agent_result' && (item.status === 'error' || item.status === 'provider_error' || item.status === 'cancelled')) {
                          const isError = item.status === 'error' || item.status === 'provider_error';
                          const isProviderError = item.status === 'provider_error';
                          return (
                            <div
                              key={item.id}
                              className="animate-fade-in"
                              style={{
                                padding: 'var(--space-md) var(--space-lg)',
                                background: isError ? 'rgba(239, 68, 68, 0.04)' : 'rgba(245, 158, 11, 0.04)',
                                borderLeft: isError ? '3.5px solid rgba(239, 68, 68, 0.8)' : '3.5px solid rgba(245, 158, 11, 0.8)',
                                borderTop: '1px solid rgba(255, 255, 255, 0.03)',
                                borderRight: '1px solid rgba(255, 255, 255, 0.03)',
                                borderBottom: '1px solid rgba(255, 255, 255, 0.03)',
                                borderRadius: 'var(--border-radius-md)',
                                marginTop: 'var(--space-sm)',
                                marginBottom: 'var(--space-lg)',
                                display: 'flex',
                                alignItems: 'center',
                                gap: '14px',
                                boxShadow: '0 4px 16px rgba(0, 0, 0, 0.15)',
                                backdropFilter: 'blur(10px)',
                                WebkitBackdropFilter: 'blur(10px)'
                              }}
                            >
                              <div style={{
                                width: '32px',
                                height: '32px',
                                borderRadius: '50%',
                                background: isError ? 'rgba(239, 68, 68, 0.15)' : 'rgba(245, 158, 11, 0.15)',
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'center',
                                flexShrink: 0
                              }}>
                                <ABIcon
                                  name={isError ? 'warning' : 'stop'}
                                  size={15}
                                  style={{ color: isError ? '#ef4444' : '#f59e0b', opacity: 0.95 }}
                                />
                              </div>
                              <div style={{ flex: 1 }}>
                                <div style={{ fontSize: '0.75em', color: isError ? '#ef4444' : '#f59e0b', fontWeight: '700', textTransform: 'uppercase', letterSpacing: '0.6px', marginBottom: '3px' }}>
                                  {isProviderError ? 'API Request Error' : isError ? 'System Execution Error' : 'System Session Cancelled'}
                                </div>
                                <div style={{ color: 'var(--text-primary)', fontSize: '0.92em', lineHeight: 1.4, fontWeight: '500' }}>
                                  {item.text}
                                </div>
                                {item.details && (
                                  <details style={{ marginTop: '10px' }}>
                                    <summary style={{ cursor: 'pointer', color: 'var(--text-secondary)', fontSize: '0.82em' }}>
                                      Exact API diagnostics
                                    </summary>
                                    <pre style={{
                                      marginTop: '8px',
                                      padding: '10px',
                                      borderRadius: '6px',
                                      background: 'rgba(0, 0, 0, 0.35)',
                                      color: '#fca5a5',
                                      fontSize: '0.78em',
                                      lineHeight: 1.5,
                                      whiteSpace: 'pre-wrap',
                                      overflowWrap: 'anywhere'
                                    }}>
                                      {[
                                        `Provider: ${item.details.provider || 'unknown'}`,
                                        `Model: ${item.details.model || 'unknown'}`,
                                        `Status: ${item.details.status_code || 'unknown'}`,
                                        `Exception: ${item.details.exception_type || 'unknown'}`,
                                        `Attempt: ${item.details.attempt ?? 'unknown'}`,
                                        `Elapsed: ${item.details.elapsed_seconds ?? 'unknown'}s`,
                                        `Retrying: ${item.details.will_retry ?? item.details.retryable ?? false}`,
                                        `API message: ${item.details.api_message || item.text}`
                                      ].join('\n')}
                                    </pre>
                                  </details>
                                )}
                              </div>
                            </div>
                          );
                        }

                        return (
                          <div
                            key={item.id}
                            className="animate-fade-in agent-response-card"
                            style={{
                              alignSelf: 'stretch',
                              marginRight: 'auto',
                              maxWidth: '100%',
                              width: '100%'
                            }}
                          >
                            {(() => {
                              // Helper function to render a list of cards in a grid row format
                              const renderCardList = (cardsList, groupKey) => {
                                if (!cardsList || cardsList.length === 0) return null;
                                const rows = [];
                                let currentRow = null;
                                cardsList.forEach((card, idx) => {
                                  const isNewRow = card.new_row || idx === 0;
                                  if (isNewRow || !currentRow) {
                                    currentRow = { cards: [card], row_total: card.row_total || 1 };
                                    rows.push(currentRow);
                                  } else {
                                    currentRow.cards.push(card);
                                  }
                                });

                                return (
                                  <div style={{ marginTop: '16px', marginBottom: '16px', display: 'flex', flexDirection: 'column', gap: '10px', width: '100%' }}>
                                    {rows.map((row, rowIdx) => {
                                      const effectiveTotal = Math.max(1, Math.min(4, row.cards.length));

                                      // Compute shared maximum height for all cards in this row
                                      let rowMaxHeight = 50;
                                      row.cards.forEach((c, cIdx) => {
                                        const cid = 'inline-' + item.id + '-' + groupKey + '-' + c.title + '-' + cIdx;
                                        const h = cardHeights[cid] || 50;
                                        if (h > rowMaxHeight) rowMaxHeight = h;
                                      });

                                      return (
                                        <div
                                          key={rowIdx}
                                          className="custom-cards-row"
                                          style={{
                                            display: 'grid',
                                            gridTemplateColumns: `repeat(${effectiveTotal}, 1fr)`,
                                            gap: '10px',
                                            width: '100%'
                                          }}
                                        >
                                          {row.cards.map((card, cardIdx) => {
                                            // Construct a unique key combining item ID, groupKey, title and index
                                            const cardId = 'inline-' + item.id + '-' + groupKey + '-' + card.title + '-' + cardIdx;
                                            // Apply the max height of the row to all cards in this row!
                                            const forcedHeight = rowMaxHeight;

                                            const getThemeVal = (varName, defaultVal) => {
                                              const val = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
                                              return val || defaultVal;
                                            };
                                            const bg = getThemeVal('--bg-primary', '#0b0b0e');
                                            const bgSecondary = getThemeVal('--bg-secondary', '#141419');
                                            const textPrimary = getThemeVal('--text-primary', '#ffffff');
                                            const textSecondary = getThemeVal('--text-secondary', '#9ca3af');
                                            const accent = getThemeVal('--accent-color', '#aa3bff');
                                            const success = getThemeVal('--status-running', '#34d399');
                                            const warning = getThemeVal('--status-approval', '#fbbf24');
                                            const danger = getThemeVal('--status-error', '#f87171');
                                            const radiusSm = getThemeVal('--border-radius-sm', '4px');
                                            const radiusMd = getThemeVal('--border-radius-md', '8px');
                                            const radiusLg = getThemeVal('--border-radius-lg', '12px');

                                            const themeStyles = `:root{--bg:${bg};--bg-secondary:${bgSecondary};--text-primary:${textPrimary};--text-secondary:${textSecondary};--accent:${accent};--success:${success};--warning:${warning};--danger:${danger};--radius-sm:${radiusSm};--radius-md:${radiusMd};--radius-lg:${radiusLg};}body{margin:0;padding:0;background:transparent;color:var(--text-primary);overflow:hidden;}`;
                                            const cspMeta = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; script-src 'self' 'unsafe-inline'; font-src 'self' https://cdn.jsdelivr.net; img-src 'self' data: https:;">`;

                                            const srcdoc = `<!DOCTYPE html><html><head>${cspMeta}<style>${themeStyles}html,body{height:100%;}#cw{min-height:100%;display:flex;flex-direction:column;}#cw>div{flex:1;box-sizing:border-box;}</style><script>window.addEventListener('load',()=>{const w=document.getElementById('cw');if(!w)return;const send=()=>{const width=w.offsetWidth;if(width===0)return;const cl=w.cloneNode(true);cl.style.position='absolute';cl.style.visibility='hidden';cl.style.minHeight='0';cl.style.height='auto';cl.style.width=width+'px';cl.querySelectorAll(':scope > div').forEach(c=>{c.style.flex='none';c.style.height='auto';c.style.minHeight='0';});document.body.appendChild(cl);const h=cl.offsetHeight;document.body.removeChild(cl);window.parent.postMessage({type:'iframe_resize',cardId:'${cardId}',height:h},'*');};const obs=new ResizeObserver(send);obs.observe(w);send();});<\/script></head><body><div id="cw">${card.widget_code || ''}</div></body></html>`;

                                            return (
                                              <iframe
                                                key={cardId}
                                                className="custom-card-iframe"
                                                sandbox="allow-scripts"
                                                srcDoc={srcdoc}
                                                style={{ width: '100%', height: `${forcedHeight}px`, border: 'none', overflow: 'hidden', display: 'block' }}
                                                title={card.title}
                                                data-card-id={cardId}
                                              />
                                            );
                                          })}
                                        </div>
                                      );
                                    })}
                                  </div>
                                );
                              };

                              const text = item.text || "";
                              const inlineCards = item.inline_cards;

                              // Check if legacy inline_cards format (array) or empty or not an object
                              if (!inlineCards || Array.isArray(inlineCards) || typeof inlineCards !== 'object') {
                                return (
                                  <>
                                    <div
                                      className="prose"
                                      style={{ color: 'var(--text-primary)', fontSize: '1.1em', width: '100%' }}
                                      dangerouslySetInnerHTML={{ __html: parseMarkdown(text) }}
                                    />
                                    {Array.isArray(inlineCards) && inlineCards.length > 0 && renderCardList(inlineCards, 'legacy')}
                                  </>
                                );
                              }

                              // New dictionary-based flow
                              const segments = [];
                              const regex = /\[CARDS:([a-zA-Z0-9_-]+)\]/g;
                              let lastIndex = 0;
                              let match;
                              const referencedGroups = new Set();

                              while ((match = regex.exec(text)) !== null) {
                                const textSegment = text.slice(lastIndex, match.index);
                                if (textSegment) {
                                  segments.push({ type: 'text', content: textSegment });
                                }
                                const groupId = match[1];
                                segments.push({ type: 'cards', groupId: groupId });
                                referencedGroups.add(groupId);
                                lastIndex = regex.lastIndex;
                              }

                              const remainingText = text.slice(lastIndex);
                              if (remainingText) {
                                segments.push({ type: 'text', content: remainingText });
                              }

                              // Collect groups that were not explicitly referenced in the text and append them at the end
                              const unreferencedGroups = Object.keys(inlineCards).filter(gid => !referencedGroups.has(gid));
                              unreferencedGroups.forEach(gid => {
                                segments.push({ type: 'cards', groupId: gid });
                              });

                              return (
                                <>
                                  {segments.map((seg, idx) => {
                                    if (seg.type === 'text') {
                                      // Render a text block
                                      if (!seg.content) return null;
                                      return (
                                        <div
                                          key={`text-${idx}`}
                                          className="prose"
                                          style={{ color: 'var(--text-primary)', fontSize: '1.1em', width: '100%', marginBottom: '8px' }}
                                          dangerouslySetInnerHTML={{ __html: parseMarkdown(seg.content) }}
                                        />
                                      );
                                    } else {
                                      // Render the card list for this groupId
                                      const cards = inlineCards[seg.groupId];
                                      return (
                                        <React.Fragment key={`cards-${seg.groupId}-${idx}`}>
                                          {renderCardList(cards, seg.groupId)}
                                        </React.Fragment>
                                      );
                                    }
                                  })}
                                </>
                              );
                            })()}
                          </div>
                        );
                      });
                    })()}
                  </div>
                )}
                <div ref={timelineEndRef} />
              </div>
            </div>

            {/* Prompt Input Area */}
            <div className="chat-prompt-wrapper">
              {/* Live Execution Status Bar */}
              {['running', 'thinking', 'queued', 'cancelling'].includes(sessionStatus) && (
                <div className="execution-status-bar">
                  <div style={{ display: 'flex', alignItems: 'center', gap: '16px', fontSize: '0.82em', color: 'var(--text-secondary)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span className="execution-spinner">
                        <ABIcon name="zap" size={14} style={{ color: 'var(--status-thinking)' }} />
                      </span>
                      <span>
                        {sessionStatus === 'queued'
                          ? 'Request is safely queued...'
                          : sessionStatus === 'cancelling'
                            ? 'Stopping after the provider call releases...'
                            : 'Agent Black is active...'}
                      </span>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                      <span>Elapsed: <strong>{runningSeconds}s</strong></span>
                      {activeKeyDisplay && (
                        <span>Key: <strong style={{ color: 'var(--status-thinking)', fontFamily: 'var(--font-mono)' }}>{activeKeyDisplay}</strong></span>
                      )}
                      <button
                        onClick={stopSessionExecution}
                        className="btn btn-danger"
                        style={{
                          padding: '2px 8px',
                          fontSize: '0.8em',
                          lineHeight: '1.2',
                          borderRadius: '4px',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          border: 'none',
                          cursor: 'pointer'
                        }}
                      >
                        <ABIcon name="stop" size={12} /> Stop
                      </button>
                    </div>
                  </div>
                </div>
              )}
              <div style={{ display: 'flex', alignItems: 'center', width: '100%', maxWidth: '1100px', margin: '0 auto' }}>
                <div className="cupertino-input-capsule">
                  <input
                    type="text"
                    value={inputMessage}
                    onChange={(e) => setInputMessage(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && (currentSessionId ? sendChatMessage() : createNewSession())}
                    placeholder={currentSessionId ? "Delegate goal or request action..." : "Enter overall goal to start session..."}
                    className="cupertino-input-field"
                  />
                  <button
                    onClick={currentSessionId ? sendChatMessage : createNewSession}
                    className="cupertino-send-btn"
                    title={currentSessionId ? "Send Goal" : "Launch Session"}
                  >
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                      <line x1="12" y1="19" x2="12" y2="5"></line>
                      <polyline points="5 12 12 5 19 12"></polyline>
                    </svg>
                  </button>
                </div>
              </div>
            </div>
          </section>

          {/* WORKSPACE Split-Screen File Panel */}
          {activePanel === 'workspace' && openFile && (
            <section className="glass-panel workspace-panel-container animate-slide-in" style={{ zIndex: 6 }}>
              {/* Header */}
              <div style={{ padding: 'var(--space-sm) var(--space-md)', borderBottom: '1px solid var(--border-color)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'rgba(0,0,0,0.15)' }}>
                <div>
                  <div style={{ fontSize: '0.85em', fontWeight: '600', color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <ABIcon name="terminal" size={14} /> Workspace Panel: <span style={{ color: 'var(--accent-color)', fontFamily: 'var(--font-mono)' }}>{openFile.path}</span>
                  </div>
                </div>
                <button
                  onClick={() => { setActivePanel(null); setOpenFile(null); }}
                  className="btn"
                  style={{ padding: '4px 8px', border: 'none', background: 'transparent', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '4px' }}
                >
                  Close <ABIcon name="close" size={10} />
                </button>
              </div>

              {workspaceMessage.text && (
                <div style={{
                  padding: 'var(--space-xs) var(--space-md)',
                  backgroundColor: workspaceMessage.type === 'success' ? 'rgba(52, 211, 153, 0.1)' : 'rgba(248, 113, 113, 0.1)',
                  color: workspaceMessage.type === 'success' ? '#34d399' : '#f87171',
                  fontSize: '0.8em',
                  borderBottom: '1px solid var(--border-color)'
                }}>
                  {workspaceMessage.text}
                </div>
              )}

              {/* Tab controls */}
              <div style={{ display: 'flex', borderBottom: '1px solid var(--border-color)', background: 'rgba(0,0,0,0.05)', fontSize: '0.85em' }}>
                <button
                  onClick={() => setWorkspaceTab('editor')}
                  style={{
                    padding: 'var(--space-sm) var(--space-md)',
                    background: workspaceTab === 'editor' ? 'var(--bg-primary)' : 'transparent',
                    border: 'none',
                    borderBottom: workspaceTab === 'editor' ? '2px solid var(--accent-color)' : 'none',
                    color: workspaceTab === 'editor' ? 'var(--text-primary)' : 'var(--text-secondary)',
                    cursor: 'pointer',
                    fontWeight: workspaceTab === 'editor' ? '600' : '400'
                  }}
                >
                  Editor / Viewer
                </button>
                <button
                  onClick={() => setWorkspaceTab('diff')}
                  style={{
                    padding: 'var(--space-sm) var(--space-md)',
                    background: workspaceTab === 'diff' ? 'var(--bg-primary)' : 'transparent',
                    border: 'none',
                    borderBottom: workspaceTab === 'diff' ? '2px solid var(--accent-color)' : 'none',
                    color: workspaceTab === 'diff' ? 'var(--text-primary)' : 'var(--text-secondary)',
                    cursor: 'pointer',
                    fontWeight: workspaceTab === 'diff' ? '600' : '400'
                  }}
                >
                  Diff Comparison
                </button>

                <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', paddingRight: 'var(--space-sm)' }}>
                  <button
                    onClick={saveWorkspaceFile}
                    className={`btn ${workspaceTab === 'editor' ? 'btn-primary' : ''}`}
                    style={{ padding: '3px 10px', fontSize: '0.8em' }}
                  >
                    Save File
                  </button>
                </div>
              </div>

              {/* Content */}
              <div style={{ flex: 1, overflow: 'hidden', display: 'flex', minHeight: 0 }}>
                {workspaceTab === 'editor' && (
                  <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
                    <div className="editor-line-numbers">
                      {openFile.content.split('\n').map((_, i) => (
                        <div key={i}>{i + 1}</div>
                      ))}
                    </div>
                    <textarea
                      value={openFile.content}
                      onChange={(e) => handleWorkspaceTextChange(e.target.value)}
                      style={{
                        flex: 1,
                        border: 'none',
                        background: 'rgba(0,0,0,0.1)',
                        color: '#f3f4f6',
                        fontFamily: 'var(--font-mono)',
                        fontSize: '0.9em',
                        lineHeight: 1.5,
                        padding: 'var(--space-md)',
                        resize: 'none',
                        outline: 'none',
                        overflowY: 'auto'
                      }}
                    />
                  </div>
                )}

                {workspaceTab === 'diff' && (
                  <div style={{ flex: 1, overflowY: 'auto', padding: 'var(--space-md)', background: '#020204', fontFamily: 'var(--font-mono)', fontSize: '0.85em', lineHeight: 1.5 }}>
                    {computeDiff(openFile.original, openFile.content).map((diffLine, i) => (
                      <div
                        key={i}
                        style={{
                          backgroundColor:
                            diffLine.type === 'added' ? 'rgba(52, 211, 153, 0.08)' :
                              diffLine.type === 'removed' ? 'rgba(248, 113, 113, 0.08)' : 'transparent',
                          color:
                            diffLine.type === 'added' ? '#34d399' :
                              diffLine.type === 'removed' ? '#f87171' : 'var(--text-secondary)',
                          paddingLeft: '6px',
                          borderLeft:
                            diffLine.type === 'added' ? '3px solid #34d399' :
                              diffLine.type === 'removed' ? '3px solid #f87171' : 'none',
                          whiteSpace: 'pre-wrap'
                        }}
                      >
                        {diffLine.type === 'added' ? '+ ' : diffLine.type === 'removed' ? '- ' : '  '}
                        {diffLine.text}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </section>
          )}

        </div>

        {/* ─── DRAGGABLE OS APPLICATIONS WINDOWS ─────────────────────────────────── */}

        {/* App 1: Calendar.app */}
        {renderOSWindow('calendar', 'Calendar.app', 'calendar', (
          <CalendarApp
            calendarEvents={calendarEvents}
            fetchCalendar={fetchCalendar}
            apiHost={apiHost}
            ABIcon={ABIcon}
          />
        ))}

        {/* App 2: Vault.app */}
        {renderOSWindow('vault', 'Vault.app', 'lock', (
          <div style={{ display: 'flex', flexDirection: 'column', height: '100%', position: 'relative' }}>
            {!vaultUnlocked ? (
              // PIN unlock view
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 'var(--space-md)', padding: 'var(--space-lg)' }}>
                <div style={{ display: 'flex', justifyContent: 'center', margin: 'var(--space-md) 0' }}>
                  <ABIcon name="lock" size={48} strokeWidth={1} style={{ opacity: 0.8 }} />
                </div>
                <h3 style={{ fontSize: '1em', fontWeight: '600' }}>Vault is Secured</h3>
                <p style={{ fontSize: '0.82em', color: 'var(--text-secondary)' }}>Enter your 16-character master PIN to unlock details</p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', width: '220px' }}>
                  <input
                    type="password"
                    placeholder="Enter 16-char PIN"
                    value={vaultPinInput}
                    onChange={e => setVaultPinInput(e.target.value)}
                    className="input-box"
                    style={{ textAlign: 'center', letterSpacing: '2px' }}
                  />
                  <button onClick={handleVaultUnlock} className="btn btn-primary" style={{ marginTop: 'var(--space-sm)' }}>Unlock Vault</button>
                  {vaultStatusMsg && <div style={{ color: 'var(--status-error)', fontSize: '0.8em', textAlign: 'center', marginTop: '4px' }}>{vaultStatusMsg}</div>}
                </div>
              </div>
            ) : (
              // Dashboard View
              <div style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: 'var(--space-md)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--border-color)', paddingBottom: 'var(--space-sm)', flexShrink: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ height: '8px', width: '8px', borderRadius: '50%', backgroundColor: 'var(--status-running)' }}></span>
                    <strong style={{ fontSize: '0.9em' }}>Vault Active (Decrypted in Memory)</strong>
                  </div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button onClick={() => setShowAddEntryModal(true)} className="btn btn-primary" style={{ padding: '4px 12px' }}>+ Add Credential</button>
                    <button onClick={handleVaultLock} className="btn btn-danger" style={{ padding: '4px 12px' }}>Lock Vault</button>
                  </div>
                </div>

                {/* Grid layout */}
                <div style={{ flex: 1, overflowY: 'auto', minHeight: 0 }}>
                  <div className="vault-entries-grid">
                    {vaultEntries.length === 0 ? (
                      <div style={{ gridColumn: '1/-1', color: 'var(--text-muted)', textAlign: 'center', padding: 'var(--space-xl)', fontStyle: 'italic' }}>
                        No credential records saved yet.
                      </div>
                    ) : (
                      vaultEntries.map(e => (
                        <div
                          key={e.id}
                          className="glass-card vault-entry-card"
                          onClick={() => viewVaultEntryDetail(e.id)}
                        >
                          <div className="vault-entry-score-badge" style={{
                            backgroundColor: e.security_score >= 80 ? 'rgba(52,211,153,0.1)' : e.security_score >= 50 ? 'rgba(234,179,8,0.1)' : 'rgba(248,113,113,0.1)',
                            color: e.security_score >= 80 ? '#34d399' : e.security_score >= 50 ? '#eab308' : '#f87171'
                          }}>
                            {e.security_score}
                          </div>
                          <h4 style={{ fontWeight: '600', marginRight: '30px', color: 'var(--text-primary)' }}>{e.name}</h4>
                          <div style={{ fontSize: '0.78em', color: 'var(--text-secondary)' }}>Platform: {e.platform}</div>
                          <div style={{ fontSize: '0.78em', color: 'var(--text-muted)', wordBreak: 'break-all' }}>{e.email || e.username}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>

                {/* Entry detail popup overlay */}
                {selectedEntry && (
                  <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.6)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 40 }}>
                    <div className="glass-panel" style={{ padding: 'var(--space-lg)', maxWidth: '400px', width: '90%', display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px' }}>
                        <h3 style={{ fontSize: '1em', fontWeight: '600', display: 'flex', alignItems: 'center', gap: '6px' }}>
                          <ABIcon name="lock" size={14} /> credential.info
                        </h3>
                        <div style={{ fontSize: '0.8em', padding: '2px 6px', borderRadius: '10px', background: 'rgba(255,255,255,0.05)', fontWeight: 'bold' }}>
                          Score: {selectedEntry.security_score}
                        </div>
                      </div>
                      <div style={{ fontSize: '0.85em', display: 'flex', flexDirection: 'column', gap: '6px', margin: '4px 0' }}>
                        <div><strong>Title:</strong> {selectedEntry.name}</div>
                        <div><strong>Platform:</strong> {selectedEntry.platform}</div>
                        <div><strong>Category:</strong> {selectedEntry.category}</div>
                        <div><strong>Username:</strong> {selectedEntry.username || '(none)'}</div>
                        <div><strong>Email:</strong> {selectedEntry.email || '(none)'}</div>
                        <div style={{ background: '#020204', padding: '6px', border: '1px solid var(--border-color)', borderRadius: '4px', marginTop: '4px' }}>
                          <strong>Decrypted Password:</strong> <code style={{ color: 'var(--accent-color)', wordBreak: 'break-all' }}>{selectedEntry.password}</code>
                        </div>
                        {selectedEntry.phone_number && <div><strong>Phone:</strong> {selectedEntry.phone_number}</div>}
                        {selectedEntry.notes && <div><strong>Notes:</strong> {selectedEntry.notes}</div>}
                      </div>
                      <div style={{ display: 'flex', gap: '8px', justifyContent: 'space-between', marginTop: 'var(--space-sm)' }}>
                        <button onClick={() => deleteVaultEntry(selectedEntry.id)} className="btn btn-danger" style={{ padding: '4px 10px' }}>Delete Entry</button>
                        <button onClick={() => setSelectedEntry(null)} className="btn">Close</button>
                      </div>
                    </div>
                  </div>
                )}

                {/* Add Entry overlay form */}
                {showAddEntryModal && (
                  <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.7)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 45 }}>
                    <div className="glass-panel" style={{ padding: 'var(--space-lg)', maxWidth: '400px', width: '90%', display: 'flex', flexDirection: 'column', gap: 'var(--space-sm)' }}>
                      <h3 style={{ fontSize: '1em', fontWeight: '600', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <ABIcon name="lock" size={14} /> Add Secure Credentials
                      </h3>
                      <input type="text" placeholder="Title/Name" value={newEntry.name} onChange={e => setNewEntry({ ...newEntry, name: e.target.value })} className="input-box" />
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <input type="text" placeholder="Platform" value={newEntry.platform} onChange={e => setNewEntry({ ...newEntry, platform: e.target.value })} className="input-box" style={{ flex: 1 }} />
                        <select value={newEntry.category} onChange={e => setNewEntry({ ...newEntry, category: e.target.value })} className="input-box" style={{ flex: 1 }}>
                          <option value="work">Work</option>
                          <option value="finance">Finance</option>
                          <option value="social">Social</option>
                          <option value="personal">Personal</option>
                        </select>
                      </div>
                      <input type="email" placeholder="Email" value={newEntry.email} onChange={e => setNewEntry({ ...newEntry, email: e.target.value })} className="input-box" />
                      <input type="text" placeholder="Username" value={newEntry.username} onChange={e => setNewEntry({ ...newEntry, username: e.target.value })} className="input-box" />
                      <input type="password" placeholder="Password" value={newEntry.password} onChange={e => setNewEntry({ ...newEntry, password: e.target.value })} className="input-box" />
                      <input type="text" placeholder="Recovery Email" value={newEntry.recovery_email} onChange={e => setNewEntry({ ...newEntry, recovery_email: e.target.value })} className="input-box" />
                      <input type="text" placeholder="Phone Number" value={newEntry.phone_number} onChange={e => setNewEntry({ ...newEntry, phone_number: e.target.value })} className="input-box" />
                      <textarea placeholder="Notes" value={newEntry.notes} onChange={e => setNewEntry({ ...newEntry, notes: e.target.value })} className="input-box" style={{ height: '50px', resize: 'none' }} />
                      <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end', marginTop: 'var(--space-sm)' }}>
                        <button onClick={() => setShowAddEntryModal(false)} className="btn">Cancel</button>
                        <button onClick={addVaultEntry} className="btn btn-primary">Save Securely</button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}

        {/* App 3: Todo.app */}
        {renderOSWindow('todo', 'Todo.app', 'check', (
          <div style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: 'var(--space-md)' }}>

            {/* Quick Add Form */}
            <div style={{ display: 'flex', gap: '8px', marginBottom: 'var(--space-md)', flexShrink: 0 }}>
              <input
                type="text"
                placeholder="Add new task..."
                value={newTodoItem.text}
                onChange={e => setNewTodoItem({ ...newTodoItem, text: e.target.value })}
                onKeyDown={e => {
                  if (e.key === 'Enter' && newTodoItem.text.trim()) {
                    addTodoItem();
                  }
                }}
                className="input-box"
                style={{ flex: 1 }}
              />
              <select value={newTodoItem.category} onChange={e => setNewTodoItem({ ...newTodoItem, category: e.target.value })} className="input-box" style={{ width: '100px' }}>
                <option value="work">Work</option>
                <option value="personal">Personal</option>
                <option value="urgent">Urgent</option>
              </select>
              <button
                onClick={addTodoItem}
                className="btn btn-primary"
              >
                Add
              </button>
            </div>

            {/* List */}
            <div style={{ flex: 1, overflowY: 'auto', minHeight: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-md)' }}>

              {/* Category: Work */}
              <div>
                <h3 style={{ fontSize: '0.85em', fontWeight: '600', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px', color: 'var(--text-secondary)', marginBottom: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <ABIcon name="briefcase" size={14} /> Work Items
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  {memories.facts.filter(f => f.content.includes('[Todo / work]')).length === 0 ? (
                    <div style={{ fontSize: '0.8em', color: 'var(--text-muted)', fontStyle: 'italic' }}>No work items pending.</div>
                  ) : (
                    memories.facts.filter(f => f.content.includes('[Todo / work]')).map(f => (
                      <div key={f.id} className="glass-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '6px 10px', fontSize: '0.85em' }}>
                        <span>{f.content.replace('[Todo / work]', '').trim()}</span>
                        <button
                          onClick={() => checkTodoItem(f.id)}
                          className="btn btn-danger"
                          style={{ padding: '2px 6px', fontSize: '0.75em', border: 'none', cursor: 'pointer' }}
                        >
                          Check
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Category: Personal */}
              <div>
                <h3 style={{ fontSize: '0.85em', fontWeight: '600', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px', color: 'var(--text-secondary)', marginBottom: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <ABIcon name="home" size={14} /> Personal Items
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  {memories.facts.filter(f => f.content.includes('[Todo / personal]')).length === 0 ? (
                    <div style={{ fontSize: '0.8em', color: 'var(--text-muted)', fontStyle: 'italic' }}>No personal items pending.</div>
                  ) : (
                    memories.facts.filter(f => f.content.includes('[Todo / personal]')).map(f => (
                      <div key={f.id} className="glass-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '6px 10px', fontSize: '0.85em' }}>
                        <span>{f.content.replace('[Todo / personal]', '').trim()}</span>
                        <button
                          onClick={() => checkTodoItem(f.id)}
                          className="btn btn-danger"
                          style={{ padding: '2px 6px', fontSize: '0.75em', border: 'none', cursor: 'pointer' }}
                        >
                          Check
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Category: Urgent */}
              <div>
                <h3 style={{ fontSize: '0.85em', fontWeight: '600', borderBottom: '1px solid var(--border-color)', paddingBottom: '4px', color: 'var(--status-error)', marginBottom: '8px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <ABIcon name="fire" size={14} /> Urgent Priority
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  {memories.facts.filter(f => f.content.includes('[Todo / urgent]')).length === 0 ? (
                    <div style={{ fontSize: '0.8em', color: 'var(--text-muted)', fontStyle: 'italic' }}>No urgent items pending.</div>
                  ) : (
                    memories.facts.filter(f => f.content.includes('[Todo / urgent]')).map(f => (
                      <div key={f.id} className="glass-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '6px 10px', fontSize: '0.85em' }}>
                        <span style={{ fontWeight: '500' }}>{f.content.replace('[Todo / urgent]', '').trim()}</span>
                        <button
                          onClick={() => checkTodoItem(f.id)}
                          className="btn btn-danger"
                          style={{ padding: '2px 6px', fontSize: '0.75em', border: 'none', cursor: 'pointer' }}
                        >
                          Check
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>

            </div>
          </div>
        ))}

      </main>

      {/* Awaiting Approval Overlay Modal */}
      {approvalRequest && (
        <div style={{
          position: 'absolute',
          top: 0, left: 0, right: 0, bottom: 0,
          background: 'rgba(0, 0, 0, 0.6)',
          backdropFilter: 'blur(5px)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 200,
          padding: 'var(--space-lg)'
        }}>
          <div className="glass-panel animate-slide-in" style={{
            padding: 'var(--space-lg)',
            maxWidth: '500px',
            width: '100%',
            border: '1px solid var(--status-approval)',
            display: 'flex',
            flexDirection: 'column',
            gap: 'var(--space-md)',
            boxShadow: '0 0 25px rgba(234, 179, 8, 0.08)'
          }}>
            <h3 style={{ fontSize: '1.1em', fontWeight: '600', display: 'flex', alignItems: 'center', gap: '6px', color: 'var(--status-approval)' }}>
              <ABIcon name="warning" size={18} /> HUMAN APPROVAL REQUIRED
            </h3>
            <p style={{ fontSize: '0.9em', color: 'var(--text-secondary)' }}>
              Agent Black is requesting permission to execute a safety-restricted action:
            </p>

            <div className="glass-card" style={{ background: '#020204', border: '1px solid var(--border-color)', padding: 'var(--space-md)' }}>
              <code style={{ fontFamily: 'var(--font-mono)', fontSize: '0.85em', color: '#e5e7eb', wordBreak: 'break-all' }}>
                Command / Action Ref: {approvalRequest.approval_id}
              </code>
            </div>

            <div style={{ display: 'flex', gap: 'var(--space-md)', justifyContent: 'flex-end', marginTop: 'var(--space-sm)' }}>
              <button onClick={() => handleApproval(false)} className="btn btn-danger" style={{ flex: 1 }}>Deny Action</button>
              <button onClick={() => handleApproval(true)} className="btn btn-primary" style={{ flex: 1, backgroundColor: 'var(--status-running)', borderColor: 'var(--status-running)' }}>Approve Action</button>
            </div>
          </div>
        </div>
      )}

      {/* State-of-the-Art Lock Screen Overlay */}
      {isLocked && (
        <ABLockScreen
          isUnlocking={isUnlocking}
          onUnlock={handleUnlock}
          sysInfo={sysInfo}
        />
      )}
    </div>
  );
}

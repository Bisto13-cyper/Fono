/**
 * Round-trip tests for the live Markdown editor.
 *
 * The promise: a file survives open, edit one character, and save unchanged
 * everywhere else. These tests parse and serialize every supported construct,
 * compare the text, and check that a construct the editor does not understand
 * keeps its exact text.
 *
 * Run with: node scripts/test_live_markdown.mjs
 * It needs jsdom, which is only a test dependency, not a runtime one.
 */

import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { pathToFileURL } = require('node:url');

// jsdom is a test dependency only. Look for it in the usual places, or point
// JSDOM_PATH at its module file.
async function loadJsdom() {
  const candidates = [
    process.env.JSDOM_PATH,
    'jsdom',
    '/usr/lib/node_modules/jsdom/lib/api.js',
    '/usr/local/lib/node_modules/jsdom/lib/api.js',
  ].filter(Boolean);
  for (const candidate of candidates) {
    try {
      const loaded = await import(candidate.startsWith('/') ? pathToFileURL(candidate).href : candidate);
      return loaded.JSDOM || loaded.default?.JSDOM;
    } catch {
      /* try the next one */
    }
  }
  throw new Error('jsdom is not installed; set JSDOM_PATH to jsdom/lib/api.js');
}

const JSDOM = await loadJsdom();

const dom = new JSDOM('<!doctype html><html><body></body></html>', {
  url: 'http://127.0.0.1/',
  pretendToBeVisual: true,
});
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.Node = dom.window.Node;
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.getSelection = () => dom.window.getSelection();

const moduleUrl = pathToFileURL('/downloads/build/fono/frontend/src/editors/live-markdown.js').href;
const { parseBlocks, serializeBlocks, inlineToHtml, createLiveMarkdownEditor } = await import(moduleUrl);

const results = [];
function check(name, ok, extra = '') {
  results.push({ name, ok });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${extra ? `  [${extra}]` : ''}`);
}

function roundTrip(source) {
  return serializeBlocks(parseBlocks(source));
}

const CASES = [
  ['heading 1', '# Trip plan'],
  ['heading 2', '## Day one'],
  ['heading 3', '### Morning'],
  ['paragraph', 'Two weeks in Cairo, then Alexandria.'],
  ['bold', 'This is **important** text.'],
  ['italic', 'This is *slanted* text.'],
  ['strikethrough', 'This is ~~gone~~ text.'],
  ['inline code', 'Run `npm test` first.'],
  ['link', 'See [the plan](Notes/Plan.md).'],
  ['external link', 'See [Notion](https://notion.so).'],
  ['wiki link', 'See [[Gardening]] and [[Ideas|my label]].'],
  ['bulleted list', '- Pack light\n- Bring a hat'],
  ['numbered list', '1. First\n1. Second'],
  ['to-do list', '- [ ] Book the hotel\n- [x] Renew the passport'],
  ['quote', '> The best plan survives the first day.'],
  ['divider', '---'],
  ['image', '![map](assets/map.png)'],
  ['table', '| Item | Cost |\n| --- | --- |\n| Hotel | 400 |\n| Food | 120 |'],
  ['code block', '```python\nprint("hello")\n```'],
  ['frontmatter and body', '---\ntags: [trip, 2026]\n---\n\n# Trip plan\n\nBody text.'],
  ['mixed document', [
    '---',
    'tags: [trip]',
    '---',
    '',
    '# Trip plan',
    '',
    'Two weeks in Cairo.',
    '',
    '## Packing',
    '',
    '- Passport',
    '- [ ] Charger',
    '',
    '> Keep it light.',
    '',
    '| Item | Cost |',
    '| --- | --- |',
    '| Hotel | 400 |',
    '',
    '```text',
    'one line',
    '```',
    '',
    '---',
    '',
    '![map](assets/map.png)',
  ].join('\n')],
];

for (const [name, source] of CASES) {
  const output = roundTrip(source);
  check(`round-trip: ${name}`, output.trimEnd() === source.trimEnd(), JSON.stringify(output.slice(0, 60)));
}

// A construct the editor does not understand keeps its text exactly.
const UNSUPPORTED = [
  ['indented code block', '    indented code'],
  ['html block', '<div class="note">raw html</div>'],
  ['directive', ':::note\nkept as written\n:::'],
  ['html aside', '<aside>\nkept as written\n</aside>'],
  ['heading 5', '##### Deep heading'],
];
for (const [name, source] of UNSUPPORTED) {
  const blocks = parseBlocks(source);
  const output = serializeBlocks(blocks);
  const kept = output.includes(source.trim().split('\n')[0]);
  check(`unsupported keeps its text: ${name}`, kept, JSON.stringify(output.slice(0, 60)));
  check(
    `unsupported is marked raw: ${name}`,
    blocks.some((block) => block.type === 'raw'),
    blocks.map((block) => block.type).join(','),
  );
}

// Inline conversion is escaped, so a file cannot inject HTML.
check(
  'raw HTML in text is escaped',
  inlineToHtml('<script>alert(1)</script>').includes('&lt;script&gt;'),
  inlineToHtml('<script>alert(1)</script>'),
);
check('bold becomes <strong>', inlineToHtml('**x**') === '<strong>x</strong>', inlineToHtml('**x**'));
check('code becomes <code>', inlineToHtml('`x`') === '<code>x</code>', inlineToHtml('`x`'));

// A file with CRLF and a BOM keeps its meaning (the editor works on text).
const crlf = '# Title\r\n\r\nBody.';
check('CRLF input parses to the same blocks', roundTrip(crlf) === '# Title\n\nBody.', roundTrip(crlf));

// Editing one character must not disturb the rest of the document.
const original = CASES.find(([name]) => name === 'mixed document')[1];
const edited = original.replace('Two weeks in Cairo.', 'Two weeks in Cairo!');
const editedOutput = roundTrip(edited);
check(
  'editing one character leaves the rest untouched',
  editedOutput === edited,
  editedOutput.slice(0, 80),
);

// The editor itself: build it, change a block type, read the value back.
const editor = createLiveMarkdownEditor({ initial: '# Title\n\nBody text.' });
check(
  'the editor renders a heading block',
  editor.surface.querySelector('[data-type="heading"]')?.textContent === 'Title',
  editor.surface.innerHTML.slice(0, 80),
);
check(
  'the editor renders a paragraph block',
  Array.from(editor.surface.querySelectorAll('[data-type="paragraph"]')).some(
    (element) => element.textContent === 'Body text.',
  ),
);
check('the editor reports Markdown', editor.getValue() === '# Title\n\nBody text.', editor.getValue());

const toolbarIds = Array.from(editor.toolbar.querySelectorAll('button')).map((b) => b.dataset.tool);
const required = [
  'h1', 'h2', 'h3', 'bold', 'italic', 'strike', 'code', 'link', 'image',
  'ul', 'ol', 'todo', 'quote', 'codeblock', 'table', 'divider', 'undo', 'redo',
];
check(
  'the toolbar has every required control',
  required.every((id) => toolbarIds.includes(id)),
  toolbarIds.join(','),
);
check('the toolbar is at the bottom of the editor', editor.element.lastElementChild === editor.toolbar);

// A to-do block round-trips through the DOM.
const todoEditor = createLiveMarkdownEditor({ initial: '- [ ] Book the hotel' });
check('a to-do renders a checkbox', Boolean(todoEditor.surface.querySelector('input[type="checkbox"]')));
check(
  'a to-do reads back as Markdown',
  todoEditor.getValue() === '- [ ] Book the hotel',
  todoEditor.getValue(),
);

// A table renders as a real table and reads back.
const tableEditor = createLiveMarkdownEditor({
  initial: '| Item | Cost |\n| --- | --- |\n| Hotel | 400 |',
});
check('a table renders a table element', tableEditor.surface.querySelectorAll('table tr').length === 2);
check(
  'a table reads back as Markdown',
  tableEditor.getValue() === '| Item | Cost |\n| --- | --- |\n| Hotel | 400 |',
  tableEditor.getValue(),
);

// The raw block is visible, not swallowed.
const rawEditor = createLiveMarkdownEditor({ initial: '<div class="note">raw html</div>' });
check(
  'an unsupported construct stays visible',
  rawEditor.surface.textContent.includes('<div class="note">'),
  rawEditor.surface.textContent,
);

// Arabic content is laid out right to left; the file itself does not change.
const arabicEditor = createLiveMarkdownEditor({
  initial: 'مرحبا بالعالم، هذا نص عربي.\n\nAn English line stays left to right.\n\nFono فونو mixed line here.',
});
const directions = Array.from(arabicEditor.surface.children).map((block) => ({
  dir: block.getAttribute('dir'),
  text: block.textContent.slice(0, 24),
}));
check(
  'an Arabic paragraph lets the browser decide its direction',
  directions[0]?.dir === 'auto',
  JSON.stringify(directions[0]),
);
check(
  'an English paragraph is also dir=auto, so it stays left to right',
  directions[1]?.dir === 'auto',
  JSON.stringify(directions[1]),
);
check(
  'a mixed line is dir=auto, so each run keeps its own order',
  directions[2]?.dir === 'auto',
  JSON.stringify(directions[2]),
);
check(
  'code never gets a direction, so a snippet is not reordered',
  (() => {
    const code = createLiveMarkdownEditor({ initial: '```js\nconst x = 1;\n```' });
    return code.surface.querySelector('[data-type="code"]')?.getAttribute('dir') === null;
  })(),
);
check(
  'table cells each decide their own direction',
  (() => {
    const table = createLiveMarkdownEditor({ initial: '| Place | Cost |\n| --- | --- |\n| الإسكندرية | 400 |' });
    const cell = table.surface.querySelector('td');
    return cell?.getAttribute('dir') === 'auto';
  })(),
);
check(
  'the Arabic file still round-trips byte for byte',
  arabicEditor.getValue() ===
    'مرحبا بالعالم، هذا نص عربي.\n\nAn English line stays left to right.\n\nFono فونو mixed line here.',
  JSON.stringify(arabicEditor.getValue()),
);
check(
  'an Arabic heading keeps its level and its direction',
  (() => {
    const heading = createLiveMarkdownEditor({ initial: '## خطة الرحلة' });
    const block = heading.surface.firstElementChild;
    return block.dataset.type === 'heading' && block.dataset.level === '2' && block.getAttribute('dir') === 'auto';
  })(),
);

// ---------------------------------------------------------------- 0.7 blocks
const nestedToggles = [
  '<details>',
  '<summary>Level one</summary>',
  '',
  'The outer body.',
  '',
  '<details>',
  '<summary>Level two</summary>',
  '',
  'The middle body.',
  '',
  '<details>',
  '<summary>Level three</summary>',
  '',
  'The deepest body.',
  '',
  '</details>',
  '',
  '</details>',
  '',
  '</details>',
].join('\n');

check(
  'three levels of nested toggles round-trip unchanged',
  roundTrip(nestedToggles) === nestedToggles,
  JSON.stringify(roundTrip(nestedToggles).slice(0, 120)),
);

const nested = parseBlocks(nestedToggles)[0];
check(
  'the parser keeps each toggle inside its own parent',
  nested.type === 'toggle' &&
    nested.children[0].type === 'paragraph' &&
    nested.children[1].type === 'toggle' &&
    nested.children[1].children[1].type === 'toggle' &&
    nested.children[1].children[1].children[0].text === 'The deepest body.',
  JSON.stringify(nested.children.map((child) => child.type)),
);

const newBlocks = [
  ['a callout', '> [!note] Careful\n> The second line.'],
  ['a callout with no body', '> [!warning] Read this first'],
  ['a table of contents', '[toc]'],
  ['math', '$$\ne = mc^2\n$$'],
  ['a footnote', '[^1]: The note itself.'],
  ['a bookmark', '[Notion](https://www.notion.so/product)'],
  ['an image with a caption', '![A map](/assets/map.png "The route we took")'],
  ['a table with alignment', '| Left | Middle | Right |\n| :--- | :---: | ---: |\n| a | b | c |'],
  ['a code block with a language', '```python\nprint("hello")\n```'],
  ['a code block with no language', '```\nplain text\n```'],
];

for (const [name, source] of newBlocks) {
  check(`${name} round-trips unchanged`, roundTrip(source) === source, JSON.stringify(roundTrip(source)));
}

// The rendered editor, not just the text.
const rich = createLiveMarkdownEditor({
  initial: [
    '# Plan',
    '',
    '[toc]',
    '',
    nestedToggles,
    '',
    '> [!warning] Watch out',
    '> The tide comes in fast.',
    '',
    '```js',
    'const x = 1; // one',
    '```',
    '',
    '$$\ne = mc^2\n$$',
    '',
    '[^1]: The note itself.',
    '',
    '[Notion](https://www.notion.so/product)',
    '',
    '![A map](/assets/map.png "The route we took")',
  ].join('\n'),
});

const toggleElements = rich.surface.querySelectorAll('[data-type="toggle"] details');
check('toggles render as details elements', toggleElements.length === 3, String(toggleElements.length));
check(
  'a nested toggle sits inside its parent body',
  Boolean(toggleElements[0]?.querySelector('.lm-children [data-type="toggle"] .lm-children [data-type="toggle"]')),
  'three levels',
);
check(
  'the summary text is the toggle title',
  toggleElements[0]?.querySelector('summary')?.textContent === 'Level one',
  toggleElements[0]?.querySelector('summary')?.textContent,
);
check('a callout renders with its kind', Boolean(rich.surface.querySelector('[data-type="callout"][data-kind="warning"]')));
check('the table of contents lists the headings', rich.surface.querySelectorAll('.lm-toc li').length >= 1);
check('math renders in its own block', rich.surface.querySelector('[data-type="math"]')?.textContent.includes('e = mc^2'));
check('a footnote renders with its label', rich.surface.querySelector('.lm-footnote-label')?.textContent === '[^1]');
check('a bookmark renders as a link card', Boolean(rich.surface.querySelector('.lm-bookmark .lm-bookmark-host')));
check(
  'an image caption comes from the title',
  rich.surface.querySelector('[data-type="image"] .lm-caption')?.textContent === 'The route we took',
);
check(
  'code is highlighted without changing its text',
  rich.surface.querySelector('[data-type="code"] .tok-keyword')?.textContent === 'const' &&
    rich.surface.querySelector('[data-type="code"]').textContent.includes('const x = 1;'),
  rich.surface.querySelector('[data-type="code"]')?.textContent,
);
check(
  'the heading has an anchor id',
  /^h-plan/.test(rich.surface.querySelector('[data-type="heading"]')?.id || ''),
  rich.surface.querySelector('[data-type="heading"]')?.id,
);

// A toggle remembers whether it was open.
const firstToggle = rich.surface.querySelector('[data-type="toggle"] details');
firstToggle.open = true;
firstToggle.dispatchEvent(new dom.window.Event('toggle'));
const reopened = createLiveMarkdownEditor({ initial: nestedToggles });
check(
  'an open toggle stays open the next time the page opens',
  reopened.surface.querySelector('details')?.open === true,
  String(reopened.surface.querySelector('details')?.open),
);
dom.window.localStorage.removeItem('fono.toggles.v1');

// ------------------------------------------------------- nested lists, 0.8
const nestedList = '- one\n  - two\n    - three\n1. first\n  1. second';
check(
  'a nested list keeps its depth through a save',
  roundTrip(nestedList) === nestedList,
  JSON.stringify(roundTrip(nestedList)),
);
const nestedParsed = parseBlocks(nestedList);
check(
  'each nested item knows its level',
  nestedParsed[0].level === 0 &&
    nestedParsed[1].level === 1 &&
    nestedParsed[2].level === 2 &&
    nestedParsed[4].level === 1,
  JSON.stringify(nestedParsed.map((block) => block.level)),
);

// The frontmatter is one click away, not a wall of YAML.
const front = createLiveMarkdownEditor({
  initial: '---\ntitle: أفكار\nnotion_id: 2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d\n---\n\n# Body',
});
const chip = front.surface.querySelector('[data-type="frontmatter"] details');
check('the frontmatter is collapsed behind a chip', chip && chip.open === false, String(chip?.open));
check(
  'the chip names the keys it holds',
  /title, notion_id/.test(chip?.querySelector('summary')?.textContent || ''),
  chip?.querySelector('summary')?.textContent,
);
check(
  'the frontmatter still round-trips exactly',
  front.getValue() === '---\ntitle: أفكار\nnotion_id: 2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d\n---\n\n# Body',
  JSON.stringify(front.getValue()),
);

const failed = results.filter((entry) => !entry.ok);
console.log(`\n${results.length - failed.length}/${results.length} round-trip checks passed`);
if (failed.length) {
  console.log('FAILED: ' + failed.map((entry) => entry.name).join('; '));
  process.exitCode = 1;
}

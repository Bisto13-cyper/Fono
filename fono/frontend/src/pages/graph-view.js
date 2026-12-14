/**
 * The graph view.
 *
 * The server caps how many nodes it returns, so this draws a few hundred at most
 * and says so on screen. The layout is a deterministic ring by degree rather than
 * a physics simulation: a simulation over hundreds of nodes is slow, jitters while
 * it settles, and gives a different picture every time you open it.
 */

const WIDTH = 900;
const HEIGHT = 560;

function layout(nodes, edges) {
  const centreX = WIDTH / 2;
  const centreY = HEIGHT / 2;
  const placed = new Map();
  const sorted = [...nodes].sort((a, b) => b.degree - a.degree);
  const connected = new Set(edges.flatMap((edge) => [edge.source, edge.target]));

  const rings = [
    sorted.filter((node) => node.degree > 2),
    sorted.filter((node) => node.degree > 0 && node.degree <= 2),
    sorted.filter((node) => !connected.has(node.id)),
  ];

  const positions = [];
  rings.forEach((ring, ringIndex) => {
    const radius = 70 + ringIndex * 120;
    ring.forEach((node, index) => {
      const angle = (2 * Math.PI * index) / Math.max(ring.length, 1) - Math.PI / 2;
      const point = {
        node,
        x: centreX + Math.cos(angle) * radius,
        y: centreY + Math.sin(angle) * radius,
      };
      placed.set(node.id, point);
      positions.push(point);
    });
  });
  return { positions, placed };
}

export function renderGraph(container, { graph, onOpen, focusId }) {
  container.textContent = '';

  if (!graph) {
    const note = document.createElement('p');
    note.className = 'panel-empty';
    note.textContent = 'Loading the graph…';
    container.append(note);
    return;
  }

  const header = document.createElement('div');
  header.className = 'graph-header';
  const title = document.createElement('h2');
  title.className = 'graph-title';
  title.textContent = 'Link graph';
  const note = document.createElement('p');
  note.className = 'graph-note';
  note.textContent = graph.note;
  header.append(title, note);
  container.append(header);

  if (!graph.nodes.length) {
    const empty = document.createElement('p');
    empty.className = 'panel-empty';
    empty.textContent =
      'No internal links yet. Link one page to another with [text](Other.md) or [[Other]] and the graph fills in.';
    container.append(empty);
    return;
  }

  const { positions, placed } = layout(graph.nodes, graph.edges);

  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', `0 0 ${WIDTH} ${HEIGHT}`);
  svg.setAttribute('class', 'graph-canvas');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', `${graph.nodes.length} pages and ${graph.edges.length} links`);

  for (const edge of graph.edges) {
    const from = placed.get(edge.source);
    const to = placed.get(edge.target);
    if (!from || !to) continue;
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', String(from.x));
    line.setAttribute('y1', String(from.y));
    line.setAttribute('x2', String(to.x));
    line.setAttribute('y2', String(to.y));
    line.setAttribute('class', 'graph-edge');
    svg.append(line);
  }

  for (const point of positions) {
    const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    group.setAttribute('class', 'graph-node');
    group.setAttribute('tabindex', '0');
    group.setAttribute('role', 'link');
    group.setAttribute('aria-label', point.node.title);
    group.dataset.id = point.node.id;

    const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    const radius = 6 + Math.min(point.node.degree, 12);
    circle.setAttribute('cx', String(point.x));
    circle.setAttribute('cy', String(point.y));
    circle.setAttribute('r', String(radius));
    circle.setAttribute('class', point.node.id === focusId ? 'graph-dot graph-dot-focus' : 'graph-dot');

    const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    label.setAttribute('x', String(point.x + radius + 4));
    label.setAttribute('y', String(point.y + 4));
    label.setAttribute('class', 'graph-label');
    label.textContent = point.node.title.slice(0, 28);

    const open = () => onOpen(point.node);
    group.addEventListener('click', open);
    group.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        open();
      }
    });

    group.append(circle, label);
    svg.append(group);
  }

  const frame = document.createElement('div');
  frame.className = 'graph-frame';
  frame.append(svg);
  container.append(frame);

  const legend = document.createElement('p');
  legend.className = 'graph-legend';
  legend.textContent = `${graph.returned_nodes} pages drawn · ${graph.edges.length} links · ${graph.total_nodes} items in the Vault`;
  container.append(legend);
}

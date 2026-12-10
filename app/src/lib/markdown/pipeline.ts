import { registerCacheCleanup } from '#lib/layout/idle-cleanup.js';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import remarkBreaks from 'remark-breaks';
import remarkRehype from 'remark-rehype';
import rehypeRaw from 'rehype-raw';
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize';
import { harden } from 'rehype-harden';
import rehypeKatex from 'rehype-katex';
import { cjk } from '@streamdown/cjk';
import remend from 'remend';
import { visit } from 'unist-util-visit';
import type { Root } from 'hast';
import { LruCache } from './lru';
import { transformMathDelimiters, transformSettledMathDelimiters } from './math-delims';

function codeMetadata() {
	return (tree: Root) => {
		visit(tree, 'element', (node) => {
			if (node.tagName === 'code' && node.data?.meta) node.properties.metastring = node.data.meta;
		});
	};
}

interface ProcessorOptions {
	allowedImagePrefixes: string[];
	allowDataImages: boolean;
	rewriteImages?: (src: string) => string | null;
}

const DOCUMENT_ORIGIN = 'http://verstehen.invalid';

function rewriteImageSources(rewrite?: (src: string) => string | null) {
	return (tree: Root) => {
		if (!rewrite) return;
		visit(tree, 'element', (node) => {
			if (node.tagName !== 'img' || typeof node.properties.src !== 'string') return;
			const resolved = rewrite(node.properties.src);
			if (resolved) node.properties.src = resolved;
			else delete node.properties.src;
		});
	};
}

function createProcessor({
	allowedImagePrefixes,
	allowDataImages,
	rewriteImages
}: ProcessorOptions) {
	const processor = unified()
		.use(remarkParse)
		.use(cjk.remarkPluginsBefore)
		.use(remarkGfm)
		.use(cjk.remarkPluginsAfter)
		.use(remarkBreaks)
		.use(remarkMath, { singleDollarTextMath: true })
		.use(remarkRehype, { allowDangerousHtml: true })
		.use(codeMetadata)
		.use(rehypeRaw)
		.use(rehypeSanitize, {
			...defaultSchema,
			protocols: {
				...defaultSchema.protocols,
				href: [...(defaultSchema.protocols?.href ?? []), 'tel']
			},
			attributes: {
				...defaultSchema.attributes,
				code: [...(defaultSchema.attributes?.code ?? []), 'metastring']
			}
		});
	return processor
		.use(rewriteImageSources, rewriteImages)
		.use(harden, {
			allowedLinkPrefixes: ['*'],
			allowedImagePrefixes,
			allowedProtocols: ['*'],
			allowDataImages,
			...(allowedImagePrefixes.length ? { defaultOrigin: DOCUMENT_ORIGIN } : {})
		})
		.use(rehypeKatex);
}

const processor = createProcessor({ allowedImagePrefixes: [], allowDataImages: true });

const streamingTrees = new LruCache<string, Root>(32);
const settledTrees = new LruCache<string, Root>(256);

registerCacheCleanup((evictCaches) => {
	streamingTrees.clear();
	if (evictCaches) settledTrees.clear();
});

/** Cached, shared read-only HAST; `mathTransformed` says `source` already ran `transformMathDelimiters`. */
export function parseMarkdown(
	source: string,
	streaming = true,
	{ mathTransformed = false }: { mathTransformed?: boolean } = {}
): Root {
	const transformed = mathTransformed ? source : transformSettledMathDelimiters(source);
	const cache = streaming ? streamingTrees : settledTrees;
	const cached = cache.get(transformed);
	if (cached) return cached;
	const content = streaming ? remend(transformed, { htmlTags: false }) : transformed;
	const tree = processor.runSync(processor.parse(content)) as Root;
	cache.set(transformed, tree);
	return tree;
}

/** Parses an attached Markdown file; `resolveImage` maps an image `src` to this session's file URL or null. */
export function parseDocumentMarkdown(
	source: string,
	sessionId: string,
	resolveImage: (src: string) => string | null
): Root {
	const documentProcessor = createProcessor({
		allowedImagePrefixes: [`/api/files/sessions/${encodeURIComponent(sessionId)}/content?path=`],
		allowDataImages: false,
		rewriteImages: resolveImage
	});
	const content = transformMathDelimiters(source);
	return documentProcessor.runSync(documentProcessor.parse(content)) as Root;
}

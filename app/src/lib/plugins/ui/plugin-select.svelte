<script lang="ts">
	import { Select } from '#lib/components/ui/select/index.js';
	import type { SelectProps } from '../types.js';

	let { props }: { props: SelectProps } = $props();
</script>

<Select {...props} />

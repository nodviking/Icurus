<script lang="ts">
	/** The shape of a conversation while it loads: a question, then an answer with its status and text. */
	const line = "animate-pulse rounded bg-muted";
</script>

<div class="mx-auto w-full max-w-[780px] space-y-6 px-6 py-8" aria-busy="true" aria-label="Loading the conversation">
	<div class="flex justify-end"><div class="h-11 w-[55%] animate-pulse rounded-2xl bg-raised"></div></div>
	<div>
		<div class="mb-3 flex items-center gap-2.5">
			<div class="h-5 w-5 animate-pulse rounded-full bg-muted"></div>
			<div class="{line} h-3.5 w-20"></div>
			<div class="{line} h-3 w-28 opacity-70"></div>
		</div>
		<div class="space-y-2.5 pl-[30px]">
			<div class="{line} h-5 w-[70%]"></div>
			<div class="{line} h-3.5 w-full"></div>
			<div class="{line} h-3.5 w-[92%]"></div>
			<div class="{line} h-3.5 w-[60%]"></div>
			<div class="mt-3 flex gap-2">
				<div class="h-16 w-1/3 animate-pulse rounded-lg border bg-card"></div>
				<div class="h-16 w-1/3 animate-pulse rounded-lg border bg-card"></div>
			</div>
		</div>
	</div>
	<div class="flex justify-end"><div class="h-9 w-[35%] animate-pulse rounded-2xl bg-raised"></div></div>
</div>

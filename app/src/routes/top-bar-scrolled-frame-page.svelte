<!-- A frame that starts below the top edge inside a scrolling pane, for the top bar tests. -->
<div data-testid="frame-scroller" class="absolute inset-0 overflow-auto">
	<div class="h-[calc(100%-300px)]"></div>
	<iframe
		title="Demo"
		data-testid="frame"
		srcdoc="<body style='margin:0;background:#ddd'>Demo</body>"
		class="block h-48 w-full border-0"
	></iframe>
	<div class="h-[150vh]"></div>
</div>

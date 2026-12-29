import tailwindcss from '@tailwindcss/vite';
import { sveltekit } from '@sveltejs/kit/vite';
import { hostname } from 'node:os';
import { defineConfig, loadEnv, type ProxyOptions } from 'vite';

export default defineConfig(({ mode }) => {
	const env = loadEnv(mode, new URL('.', import.meta.url).pathname, ['SORTER_']);

	const loopbackBackend = 'http://127.0.0.1:8000';
	// Opt in per installation. Only explicitly trusted clients may use the
	// dashboard as a gateway to the loopback-only machine controller.
	const clients = (env.SORTER_UI_PROXY_CLIENTS ?? '')
		.split(',')
		.map((ip) => ip.trim())
		.filter(Boolean);
	const proxyEnabled = clients.length > 0;
	const trusted = new Set(['127.0.0.1', '::1', ...clients]);
	const backend: ProxyOptions = {
		target: loopbackBackend,
		bypass(request) {
			// Vite calls this for both HTTP requests and WebSocket upgrades.
			const peer = request.socket.remoteAddress?.replace(/^::ffff:/, '');
			if (!peer || !trusted.has(peer)) return false;
			const { host, origin, upgrade } = request.headers;
			if (origin) {
				if (origin !== `http://${host}` && origin !== `https://${host}`) return false;
			} else if (upgrade || (request.method !== 'GET' && request.method !== 'HEAD')) {
				return false;
			}
		}
	};

	const proxy: Record<string, string | ProxyOptions> = proxyEnabled
		? {
				'^/ws(?:[?]|$)': { ...backend, ws: true },
				'^/(api|health|bricklink|sorting-profile|runtime-stats|runtime-variables)(/|[?]|$)':
					backend,
				'^/(stall-incident|pause|resume|state|stepper|steppers)(/|[?]|$)': backend
			}
		: {
				'/bricklink': loopbackBackend,
				'/health': loopbackBackend,
				'/sorting-profile': loopbackBackend
			};

	return {
		plugins: [tailwindcss(), sveltekit()],
		define: { 'import.meta.env.SORTER_UI_PROXY': JSON.stringify(proxyEnabled) },
		server: {
			hmr: { overlay: false },
			allowedHosts: proxyEnabled ? [hostname(), `${hostname()}.local`] : true,
			proxy
		}
	};
});

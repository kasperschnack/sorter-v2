# sv

Everything you need to build a Svelte project, powered by [`sv`](https://github.com/sveltejs/cli).

## Creating a project

If you're seeing this, you've probably already done this step. Congrats!

```sh
# create a new project in the current directory
npx sv create

# create a new project in my-app
npx sv create my-app
```

## Developing

Once you've created a project and installed dependencies with `npm install` (or `pnpm install` or `yarn`), start a development server:

```sh
npm run dev

# or start the server and open the app in a new browser tab
npm run dev -- --open
```

### Accessing the sorter through one port

When Vite and the sorter backend run on the same host, the dashboard can
forward HTTP requests, camera streams and the live WebSocket to the local API.

1. Keep the API on `127.0.0.1:8000` and the supervisor on `127.0.0.1:8001`.
2. Set `SORTER_UI_PROXY_CLIENTS` in the frontend's untracked `.env.local` to a
   comma-separated list of trusted client IP addresses. For example, replace
   `192.0.2.10` in `SORTER_UI_PROXY_CLIENTS=192.0.2.10` with the address of the
   computer that runs your browser. Loopback clients are included automatically.
3. Restart Vite and open `http://<sorter-hostname>:5173/` on a trusted client.
   The dashboard and `/health` should both respond on that port.

The proxy checks the connecting address and browser origin. Clients on the
list can control the machine. The supervisor stays local. Leaving the variable
empty retains the original direct API connection.

The `/perception-debug` page shows annotated snapshots. For numeric results,
`GET /api/perception/debug/scores/{channel_id}` returns the frame timestamp,
model, confidence cutoff, individual detection scores and final on-channel
boxes. Each response reuses the latest inference. Count distinct timestamps
when comparing models on a stationary scene.

## Building

To create a production version of your app:

```sh
npm run build
```

You can preview the production build with `npm run preview`.

> To deploy your app, you may need to install an [adapter](https://svelte.dev/docs/kit/adapters) for your target environment.

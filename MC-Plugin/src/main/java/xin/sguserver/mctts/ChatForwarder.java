package xin.sguserver.mctts;



import com.google.gson.Gson;



import java.net.URI;

import java.net.http.HttpClient;

import java.net.http.HttpRequest;

import java.net.http.HttpResponse;

import java.nio.charset.StandardCharsets;

import java.time.Duration;

import java.util.HashMap;

import java.util.Map;

import java.util.concurrent.ExecutorService;

import java.util.concurrent.Executors;

import java.util.concurrent.ThreadFactory;

import java.util.concurrent.atomic.AtomicInteger;

import java.util.concurrent.atomic.AtomicLong;



/**

 * Non-blocking HTTP forwarder. Timeouts and failures are dropped;

 * non-2xx responses are rate-limited warned so misconfig is visible.

 */

public final class ChatForwarder {

	private static final Gson GSON = new Gson();

	private static final long WARN_INTERVAL_MS = 30_000L;



	private final ModConfig config;

	private final HttpClient client;

	private final ExecutorService executor;

	private final AtomicLong lastWarnMs = new AtomicLong(0);



	public ChatForwarder(ModConfig config) {

		this.config = config;

		AtomicInteger idx = new AtomicInteger();

		ThreadFactory factory = r -> {

			Thread t = new Thread(r, "mc-tts-bridge-" + idx.incrementAndGet());

			t.setDaemon(true);

			return t;

		};

		this.executor = Executors.newFixedThreadPool(2, factory);

		this.client = HttpClient.newBuilder()

			.executor(executor)

			.connectTimeout(Duration.ofMillis(config.timeoutMs))

			.followRedirects(HttpClient.Redirect.NORMAL)

			.build();

	}



	public void sendAsync(String playerName, String message) {

		if (!config.enabled) {

			return;

		}

		if (config.apiKey == null || config.apiKey.isBlank()) {

			warnThrottled("Skip chat forward: apiKey empty");

			return;

		}



		Map<String, String> body = new HashMap<>(2);

		body.put("player_name", playerName);

		body.put("message", message);

		byte[] payload = GSON.toJson(body).getBytes(StandardCharsets.UTF_8);



		HttpRequest request;

		try {

			request = HttpRequest.newBuilder()

				.uri(URI.create(config.endpoint))

				.timeout(Duration.ofMillis(config.timeoutMs))

				.header("Content-Type", "application/json")

				.header("X-API-Key", config.apiKey)

				.POST(HttpRequest.BodyPublishers.ofByteArray(payload))

				.build();

		} catch (Exception e) {

			warnThrottled("Invalid endpoint " + config.endpoint + ": " + e);

			return;

		}



		client.sendAsync(request, HttpResponse.BodyHandlers.discarding())

			.whenComplete((response, error) -> {

				if (error != null) {

					warnThrottled("Chat forward failed for " + playerName + ": " + error);

					return;

				}

				int code = response.statusCode();

				if (code < 200 || code >= 300) {

					warnThrottled("Chat forward " + playerName + " -> HTTP " + code);

					return;

				}

				if (config.debug) {

					McTtsBridgeMod.LOGGER.debug("Chat forward {} -> HTTP {}", playerName, code);

				}

			});

	}



	private void warnThrottled(String message) {

		long now = System.currentTimeMillis();

		long prev = lastWarnMs.get();

		if (now - prev < WARN_INTERVAL_MS && !config.debug) {

			return;

		}

		if (lastWarnMs.compareAndSet(prev, now) || config.debug) {

			McTtsBridgeMod.LOGGER.warn(message);

		}

	}



	/** Shut down the HTTP executor on server stop. */

	public void shutdown() {

		try {

			executor.shutdownNow();

		} catch (Exception e) {

			McTtsBridgeMod.LOGGER.debug("executor shutdown: {}", e.toString());

		}

	}

}



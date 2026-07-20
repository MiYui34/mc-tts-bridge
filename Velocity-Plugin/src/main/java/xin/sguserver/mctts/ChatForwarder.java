package xin.sguserver.mctts;

import org.slf4j.Logger;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Non-blocking HTTP forwarder. Failures are rate-limited warned.
 */
public final class ChatForwarder {
	private static final long WARN_INTERVAL_MS = 30_000L;

	private final PluginConfig config;
	private final Logger logger;
	private final HttpClient client;
	private final ExecutorService executor;
	private final AtomicLong lastWarnMs = new AtomicLong(0);

	public ChatForwarder(PluginConfig config, Logger logger) {
		this.config = config;
		this.logger = logger;
		AtomicInteger idx = new AtomicInteger();
		ThreadFactory factory = r -> {
			Thread t = new Thread(r, "mc-tts-bridge-" + idx.incrementAndGet());
			t.setDaemon(true);
			return t;
		};
		this.executor = Executors.newFixedThreadPool(2, factory);
		this.client = HttpClient.newBuilder()
			.executor(executor)
			.version(HttpClient.Version.HTTP_1_1)
			.connectTimeout(Duration.ofMillis(config.timeoutMs))
			// Never follow redirects: 301/302/307 can drop POST body and surface as HTTP 422.
			.followRedirects(HttpClient.Redirect.NEVER)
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

		String json = buildChatJson(playerName, message);
		HttpRequest request;
		try {
			request = HttpRequest.newBuilder()
				.uri(URI.create(config.endpoint))
				.timeout(Duration.ofMillis(config.timeoutMs))
				.header("Content-Type", "application/json; charset=utf-8")
				.header("Accept", "application/json")
				.header("X-API-Key", config.apiKey)
				.POST(HttpRequest.BodyPublishers.ofString(json, StandardCharsets.UTF_8))
				.build();
		} catch (Exception e) {
			warnThrottled("Invalid endpoint " + config.endpoint + ": " + e);
			return;
		}

		if (config.debug) {
			logger.info("Chat forward POST {} bytes={} body={}", config.endpoint, json.length(), abbreviate(json, 160));
		}

		client.sendAsync(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
			.whenComplete((response, error) -> {
				if (error != null) {
					Throwable root = error;
					while (root.getCause() != null && root.getCause() != root) {
						root = root.getCause();
					}
					warnThrottled(
						"Chat forward failed for " + playerName
							+ " → " + config.endpoint
							+ " (" + root.getClass().getSimpleName()
							+ ": " + root.getMessage() + ")"
					);
					return;
				}
				int code = response.statusCode();
				if (code >= 300 && code < 400) {
					warnThrottled(
						"Chat forward " + playerName + " -> HTTP " + code
							+ " redirect (fix endpoint; do not use trailing slash). body="
							+ abbreviate(response.body(), 200)
					);
					return;
				}
				if (code < 200 || code >= 300) {
					warnThrottled(
						"Chat forward " + playerName + " -> HTTP " + code
							+ " body=" + abbreviate(response.body(), 300)
					);
					return;
				}
				if (config.debug) {
					logger.info("Chat forward {} -> HTTP {}", playerName, code);
				}
			});
	}

	/**
	 * Sync MC username → nickname to backend {@code POST /api/alias} (web console aliases).
	 */
	public void syncAliasAsync(String playerName, String alias) {
		if (!config.enabled) {
			return;
		}
		if (config.apiKey == null || config.apiKey.isBlank()) {
			warnThrottled("Skip alias sync: apiKey empty");
			return;
		}
		String url = aliasEndpoint();
		String json = "{\"player_name\":" + quote(playerName) + ",\"alias\":" + quote(alias) + "}";
		HttpRequest request;
		try {
			request = HttpRequest.newBuilder()
				.uri(URI.create(url))
				.timeout(Duration.ofMillis(config.timeoutMs))
				.header("Content-Type", "application/json; charset=utf-8")
				.header("Accept", "application/json")
				.header("X-API-Key", config.apiKey)
				.POST(HttpRequest.BodyPublishers.ofString(json, StandardCharsets.UTF_8))
				.build();
		} catch (Exception e) {
			warnThrottled("Invalid alias endpoint " + url + ": " + e);
			return;
		}

		client.sendAsync(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
			.whenComplete((response, error) -> {
				if (error != null) {
					Throwable root = error;
					while (root.getCause() != null && root.getCause() != root) {
						root = root.getCause();
					}
					logger.warn(
						"Alias sync failed for {} → {} ({}: {})",
						playerName,
						url,
						root.getClass().getSimpleName(),
						root.getMessage()
					);
					return;
				}
				int code = response.statusCode();
				if (code < 200 || code >= 300) {
					logger.warn(
						"Alias sync {} -> HTTP {} body={}",
						playerName,
						code,
						abbreviate(response.body(), 200)
					);
					return;
				}
				logger.info("Alias synced to web: {} → {}", playerName, alias);
			});
	}

	private String aliasEndpoint() {
		String ep = config.endpoint;
		if (ep.endsWith("/api/chat")) {
			return ep.substring(0, ep.length() - "/api/chat".length()) + "/api/alias";
		}
		if (ep.contains("/api/")) {
			int idx = ep.lastIndexOf("/api/");
			return ep.substring(0, idx) + "/api/alias";
		}
		while (ep.endsWith("/")) {
			ep = ep.substring(0, ep.length() - 1);
		}
		return ep + "/api/alias";
	}

	/** Minimal JSON object builder — avoids depending on a specific Gson at runtime. */
	static String buildChatJson(String playerName, String message) {
		return "{\"player_name\":" + quote(playerName) + ",\"message\":" + quote(message) + "}";
	}

	private static String quote(String value) {
		String s = value == null ? "" : value;
		StringBuilder out = new StringBuilder(s.length() + 16);
		out.append('"');
		for (int i = 0; i < s.length(); i++) {
			char c = s.charAt(i);
			switch (c) {
				case '\\' -> out.append("\\\\");
				case '"' -> out.append("\\\"");
				case '\b' -> out.append("\\b");
				case '\f' -> out.append("\\f");
				case '\n' -> out.append("\\n");
				case '\r' -> out.append("\\r");
				case '\t' -> out.append("\\t");
				default -> {
					if (c < 0x20) {
						out.append(String.format("\\u%04x", (int) c));
					} else {
						out.append(c);
					}
				}
			}
		}
		out.append('"');
		return out.toString();
	}

	private static String abbreviate(String text, int max) {
		if (text == null) {
			return "";
		}
		String oneLine = text.replace('\r', ' ').replace('\n', ' ').trim();
		if (oneLine.length() <= max) {
			return oneLine;
		}
		return oneLine.substring(0, max) + "...";
	}

	private void warnThrottled(String message) {
		long now = System.currentTimeMillis();
		long prev = lastWarnMs.get();
		if (now - prev < WARN_INTERVAL_MS && !config.debug) {
			return;
		}
		if (lastWarnMs.compareAndSet(prev, now) || config.debug) {
			logger.warn(message);
		}
	}

	public void shutdown() {
		try {
			executor.shutdownNow();
		} catch (Exception e) {
			logger.debug("executor shutdown: {}", e.toString());
		}
	}
}

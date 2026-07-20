package xin.sguserver.mctts;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import org.slf4j.Logger;

import java.io.IOException;
import java.io.Reader;
import java.io.Writer;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Runtime config: {@code plugins/mc-tts-bridge/config.json}.
 */
public final class PluginConfig {
	private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
	private static final String DEFAULT_ENDPOINT = "http://127.0.0.1:8002/api/chat";

	public String endpoint = DEFAULT_ENDPOINT;
	public String apiKey = "change-me";
	public int timeoutMs = 3000;
	public boolean enabled = true;
	public boolean debug = false;
	/** Default personal TTS state before the player uses /speak. Prefer false: must set name then /speak on. */
	public boolean defaultSpeakEnabled = false;

	public static PluginConfig load(Path dataDirectory, Logger logger) {
		Path path = dataDirectory.resolve("config.json");
		if (Files.exists(path)) {
			try (Reader reader = Files.newBufferedReader(path)) {
				PluginConfig loaded = GSON.fromJson(reader, PluginConfig.class);
				if (loaded != null) {
					loaded.normalize();
					return loaded;
				}
			} catch (Exception e) {
				logger.warn("Failed to read {}, using defaults: {}", path, e.toString());
			}
		}

		PluginConfig defaults = new PluginConfig();
		defaults.normalize();
		try {
			Files.createDirectories(path.getParent());
			try (Writer writer = Files.newBufferedWriter(path)) {
				GSON.toJson(defaults, writer);
			}
			logger.info("Wrote default config to {}", path);
		} catch (IOException e) {
			logger.warn("Could not write default config: {}", e.toString());
		}
		return defaults;
	}

	void normalize() {
		if (endpoint == null || endpoint.isBlank()) {
			endpoint = DEFAULT_ENDPOINT;
		}
		endpoint = endpoint.trim();
		// Trailing slash makes many stacks 307-redirect and drop POST body → HTTP 422.
		while (endpoint.endsWith("/") && endpoint.length() > 8) {
			endpoint = endpoint.substring(0, endpoint.length() - 1);
		}
		if (apiKey == null) {
			apiKey = "";
		} else {
			apiKey = apiKey.strip();
		}
		if (timeoutMs < 500) {
			timeoutMs = 500;
		}
		if (timeoutMs > 10_000) {
			timeoutMs = 10_000;
		}
	}
}

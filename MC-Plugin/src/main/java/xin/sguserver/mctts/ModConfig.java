package xin.sguserver.mctts;



import com.google.gson.Gson;

import com.google.gson.GsonBuilder;

import net.fabricmc.loader.api.FabricLoader;



import java.io.IOException;

import java.io.Reader;

import java.io.Writer;

import java.nio.file.Files;

import java.nio.file.Path;



/**

 * Runtime config loaded from {@code config/mc-tts-bridge.json}.

 */

public final class ModConfig {

	private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();

	private static final String DEFAULT_ENDPOINT = "http://127.0.0.1:8000/api/chat";



	public String endpoint = DEFAULT_ENDPOINT;

	public String apiKey = "change-me";

	public int timeoutMs = 3000;

	public boolean enabled = true;

	public boolean debug = false;



	public static ModConfig load() {

		Path path = FabricLoader.getInstance().getConfigDir().resolve("mc-tts-bridge.json");

		if (Files.exists(path)) {

			try (Reader reader = Files.newBufferedReader(path)) {

				ModConfig loaded = GSON.fromJson(reader, ModConfig.class);

				if (loaded != null) {

					loaded.normalize();

					return loaded;

				}

			} catch (Exception e) {

				McTtsBridgeMod.LOGGER.warn("Failed to read {}, using defaults: {}", path, e.toString());

			}

		}



		ModConfig defaults = new ModConfig();

		defaults.normalize();

		try {

			Files.createDirectories(path.getParent());

			try (Writer writer = Files.newBufferedWriter(path)) {

				GSON.toJson(defaults, writer);

			}

			McTtsBridgeMod.LOGGER.info("Wrote default config to {}", path);

		} catch (IOException e) {

			McTtsBridgeMod.LOGGER.warn("Could not write default config: {}", e.toString());

		}

		return defaults;

	}



	void normalize() {

		if (endpoint == null || endpoint.isBlank()) {

			endpoint = DEFAULT_ENDPOINT;

		}

		endpoint = endpoint.trim();

		if (apiKey == null) {

			apiKey = "";

		}

		if (timeoutMs < 500) {

			timeoutMs = 500;

		}

		if (timeoutMs > 10_000) {

			timeoutMs = 10_000;

		}

	}

}



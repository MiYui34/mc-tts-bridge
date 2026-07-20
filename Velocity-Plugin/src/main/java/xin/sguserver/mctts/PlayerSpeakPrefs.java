package xin.sguserver.mctts;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.slf4j.Logger;

import java.io.IOException;
import java.io.Reader;
import java.io.Writer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Per-player TTS prefs + display nickname. Persisted to {@code speak-prefs.json}.
 */
public final class PlayerSpeakPrefs {
	public static final int MAX_NICK_LENGTH = 16;

	private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();

	private final Path path;
	private final Logger logger;
	private final boolean defaultEnabled;
	private final Map<UUID, Entry> entries = new ConcurrentHashMap<>();

	public PlayerSpeakPrefs(Path dataDirectory, boolean defaultEnabled, Logger logger) {
		this.path = dataDirectory.resolve("speak-prefs.json");
		this.defaultEnabled = defaultEnabled;
		this.logger = logger;
		load();
	}

	public boolean isEnabled(UUID playerId) {
		Entry e = entries.get(playerId);
		if (e != null && e.enabled != null) {
			return e.enabled;
		}
		return defaultEnabled;
	}

	/** Whether the player may actually forward chat (enabled + nickname set). */
	public boolean canForward(UUID playerId) {
		return isEnabled(playerId) && hasNickname(playerId);
	}

	public boolean hasNickname(UUID playerId) {
		Entry e = entries.get(playerId);
		return e != null && e.nickname != null && !e.nickname.isBlank();
	}

	public Optional<String> getNickname(UUID playerId) {
		Entry e = entries.get(playerId);
		if (e == null || e.nickname == null || e.nickname.isBlank()) {
			return Optional.empty();
		}
		return Optional.of(e.nickname);
	}

	/**
	 * @return cleaned nickname
	 * @throws IllegalArgumentException if invalid
	 */
	public String setNickname(UUID playerId, String raw) {
		String nick = sanitizeNickname(raw);
		Entry e = entries.computeIfAbsent(playerId, id -> new Entry());
		e.nickname = nick;
		save();
		return nick;
	}

	/** Enable only if nickname already set. */
	public void setEnabled(UUID playerId, boolean enabled) {
		if (enabled && !hasNickname(playerId)) {
			throw new IllegalStateException("nickname_required");
		}
		Entry e = entries.computeIfAbsent(playerId, id -> new Entry());
		if (enabled == defaultEnabled && (e.nickname == null || e.nickname.isBlank())) {
			entries.remove(playerId);
		} else {
			e.enabled = enabled;
		}
		save();
	}

	/**
	 * Toggle enabled state.
	 * @return new enabled state
	 * @throws IllegalStateException if turning on without nickname
	 */
	public boolean toggle(UUID playerId) {
		boolean next = !isEnabled(playerId);
		setEnabled(playerId, next);
		return next;
	}

	public static String sanitizeNickname(String raw) {
		if (raw == null) {
			throw new IllegalArgumentException("empty");
		}
		StringBuilder out = new StringBuilder(raw.length());
		for (int i = 0; i < raw.length(); i++) {
			char c = raw.charAt(i);
			if (c == '§' && i + 1 < raw.length()) {
				i++;
				continue;
			}
			if (c < 0x20) {
				continue;
			}
			out.append(c);
		}
		String nick = out.toString().replace('_', ' ').trim().replaceAll("\\s+", " ");
		if (nick.isEmpty()) {
			throw new IllegalArgumentException("empty");
		}
		if (nick.length() > MAX_NICK_LENGTH) {
			throw new IllegalArgumentException("too_long");
		}
		return nick;
	}

	private void load() {
		if (!Files.exists(path)) {
			return;
		}
		try (Reader reader = Files.newBufferedReader(path)) {
			JsonElement root = JsonParser.parseReader(reader);
			if (root == null || !root.isJsonObject()) {
				return;
			}
			JsonObject obj = root.getAsJsonObject();
			for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
				UUID id;
				try {
					id = UUID.fromString(e.getKey());
				} catch (IllegalArgumentException ignored) {
					logger.warn("Ignore invalid UUID in speak-prefs: {}", e.getKey());
					continue;
				}
				JsonElement val = e.getValue();
				Entry entry = new Entry();
				// Legacy: "uuid": true/false
				if (val.isJsonPrimitive() && val.getAsJsonPrimitive().isBoolean()) {
					entry.enabled = val.getAsBoolean();
					entries.put(id, entry);
					continue;
				}
				if (val.isJsonObject()) {
					JsonObject o = val.getAsJsonObject();
					if (o.has("enabled") && o.get("enabled").isJsonPrimitive()) {
						entry.enabled = o.get("enabled").getAsBoolean();
					}
					if (o.has("nickname") && o.get("nickname").isJsonPrimitive()) {
						String n = o.get("nickname").getAsString();
						if (n != null && !n.isBlank()) {
							try {
								entry.nickname = sanitizeNickname(n);
							} catch (IllegalArgumentException ignored) {
								entry.nickname = null;
							}
						}
					}
					// Also accept "displayName" alias from older drafts
					if (entry.nickname == null && o.has("displayName") && o.get("displayName").isJsonPrimitive()) {
						try {
							entry.nickname = sanitizeNickname(o.get("displayName").getAsString());
						} catch (IllegalArgumentException ignored) {
							entry.nickname = null;
						}
					}
					entries.put(id, entry);
				}
			}
		} catch (Exception e) {
			logger.warn("Failed to read {}: {}", path, e.toString());
		}
	}

	private void save() {
		Map<String, Object> raw = new HashMap<>();
		for (Map.Entry<UUID, Entry> e : entries.entrySet()) {
			Entry ent = e.getValue();
			Map<String, Object> row = new HashMap<>();
			if (ent.enabled != null) {
				row.put("enabled", ent.enabled);
			}
			if (ent.nickname != null && !ent.nickname.isBlank()) {
				row.put("nickname", ent.nickname);
			}
			if (!row.isEmpty()) {
				raw.put(e.getKey().toString(), row);
			}
		}
		try {
			Files.createDirectories(path.getParent());
			try (Writer writer = Files.newBufferedWriter(path)) {
				GSON.toJson(raw, writer);
			}
		} catch (IOException e) {
			logger.warn("Failed to write {}: {}", path, e.toString());
		}
	}

	private static final class Entry {
		Boolean enabled;
		String nickname;
	}
}

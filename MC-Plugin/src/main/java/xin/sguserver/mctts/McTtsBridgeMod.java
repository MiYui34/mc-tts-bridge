package xin.sguserver.mctts;

import net.fabricmc.api.DedicatedServerModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.message.v1.ServerMessageEvents;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Server-only chat forwarder. No game logic; HTTP is always async with short timeout.
 */
public final class McTtsBridgeMod implements DedicatedServerModInitializer {
	public static final String MOD_ID = "mc-tts-bridge";
	public static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

	private static ModConfig config;
	private static ChatForwarder forwarder;

	@Override
	public void onInitializeServer() {
		config = ModConfig.load();
		forwarder = new ChatForwarder(config);

		ServerMessageEvents.CHAT_MESSAGE.register((message, sender, params) -> {
			String playerName = sender.getGameProfile().name();
			if (playerName == null || playerName.isBlank()) {
				playerName = sender.getName().getString();
			}
			String raw = message.decoratedContent().getString();
			String cleaned = stripFormatting(raw);
			if (cleaned.isEmpty()) {
				return;
			}
			forwarder.sendAsync(playerName, cleaned);
		});

		ServerLifecycleEvents.SERVER_STOPPING.register(server -> {
			if (forwarder != null) {
				forwarder.shutdown();
				LOGGER.info("MC-TTS-Bridge HTTP executor shut down");
			}
		});

		LOGGER.info(
			"MC-TTS-Bridge ready → {} (timeout={}ms)",
			config.endpoint,
			config.timeoutMs
		);
	}

	/** Strip Minecraft legacy color / formatting codes (§x). */
	static String stripFormatting(String input) {
		if (input == null || input.isEmpty()) {
			return "";
		}
		StringBuilder out = new StringBuilder(input.length());
		for (int i = 0; i < input.length(); i++) {
			char c = input.charAt(i);
			if (c == '§' && i + 1 < input.length()) {
				i++;
				continue;
			}
			if (c < 0x20 && c != '\n' && c != '\t') {
				continue;
			}
			out.append(c);
		}
		return out.toString().trim();
	}
}

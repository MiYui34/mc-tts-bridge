package xin.sguserver.mctts;

import com.google.inject.Inject;
import com.velocitypowered.api.command.CommandManager;
import com.velocitypowered.api.command.CommandMeta;
import com.velocitypowered.api.event.Subscribe;
import com.velocitypowered.api.event.proxy.ProxyInitializeEvent;
import com.velocitypowered.api.event.proxy.ProxyShutdownEvent;
import com.velocitypowered.api.event.player.PlayerChatEvent;
import com.velocitypowered.api.plugin.Plugin;
import com.velocitypowered.api.plugin.annotation.DataDirectory;
import com.velocitypowered.api.proxy.Player;
import com.velocitypowered.api.proxy.ProxyServer;
import org.slf4j.Logger;

import java.nio.file.Path;

/**
 * Velocity proxy chat forwarder — async HTTP only, no game logic.
 */
@Plugin(
	id = "mc-tts-bridge",
	name = "MC TTS Bridge",
	version = "1.0.0",
	description = "Forwards Velocity chat to MC-TTS-Bridge without blocking the proxy.",
	authors = {"MC-TTS-Bridge"},
	url = "https://speak.sgu-server.xin"
)
public final class McTtsBridgePlugin {
	private final ProxyServer server;
	private final Logger logger;
	private final Path dataDirectory;

	private PluginConfig config;
	private ChatForwarder forwarder;
	private PlayerSpeakPrefs speakPrefs;

	@Inject
	public McTtsBridgePlugin(ProxyServer server, Logger logger, @DataDirectory Path dataDirectory) {
		this.server = server;
		this.logger = logger;
		this.dataDirectory = dataDirectory;
	}

	@Subscribe
	public void onProxyInitialize(ProxyInitializeEvent event) {
		config = PluginConfig.load(dataDirectory, logger);
		speakPrefs = new PlayerSpeakPrefs(dataDirectory, config.defaultSpeakEnabled, logger);
		forwarder = new ChatForwarder(config, logger);

		CommandManager commands = server.getCommandManager();
		CommandMeta meta = commands.metaBuilder("speak")
			.plugin(this)
			.build();
		commands.register(meta, new SpeakCommand(speakPrefs, forwarder));

		logger.info(
			"MC-TTS-Bridge (Velocity) ready → {} (timeout={}ms, /speak default={})",
			config.endpoint,
			config.timeoutMs,
			config.defaultSpeakEnabled ? "on" : "off"
		);
	}

	@Subscribe
	public void onPlayerChat(PlayerChatEvent event) {
		if (forwarder == null || config == null || !config.enabled || speakPrefs == null) {
			return;
		}
		// Do not deny/modify chat — only observe and forward.
		Player player = event.getPlayer();
		if (!speakPrefs.canForward(player.getUniqueId())) {
			return;
		}
		// Send MC username; backend resolves speaker_aliases (synced from /speak name).
		String playerName = player.getUsername();
		String cleaned = stripFormatting(event.getMessage());
		if (cleaned.isEmpty() || cleaned.startsWith("!")) {
			// Leading ASCII '!' = silent / command-like chat, do not TTS.
			return;
		}
		forwarder.sendAsync(playerName, cleaned);
	}

	@Subscribe
	public void onProxyShutdown(ProxyShutdownEvent event) {
		if (forwarder != null) {
			forwarder.shutdown();
			logger.info("MC-TTS-Bridge HTTP executor shut down");
		}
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

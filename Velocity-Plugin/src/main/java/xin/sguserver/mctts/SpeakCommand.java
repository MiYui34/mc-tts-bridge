package xin.sguserver.mctts;

import com.velocitypowered.api.command.SimpleCommand;
import com.velocitypowered.api.proxy.Player;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.format.NamedTextColor;

import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

/**
 * {@code /speak} — personal TTS toggle; nickname required before first enable.
 */
public final class SpeakCommand implements SimpleCommand {
	private final PlayerSpeakPrefs prefs;
	private final ChatForwarder forwarder;

	public SpeakCommand(PlayerSpeakPrefs prefs, ChatForwarder forwarder) {
		this.prefs = prefs;
		this.forwarder = forwarder;
	}

	@Override
	public void execute(Invocation invocation) {
		if (!(invocation.source() instanceof Player player)) {
			invocation.source().sendMessage(
				Component.text("仅玩家可使用 /speak", NamedTextColor.RED)
			);
			return;
		}

		UUID id = player.getUniqueId();
		String[] args = invocation.arguments();
		String sub = args.length > 0 ? args[0].toLowerCase(Locale.ROOT) : "toggle";

		switch (sub) {
			case "name", "nick", "nickname", "set", "称呼" -> handleSetName(player, args);
			case "on", "enable", "true", "1" -> handleEnable(player, true);
			case "off", "disable", "false", "0" -> handleEnable(player, false);
			case "status", "state" -> handleStatus(player);
			case "toggle" -> {
				if (prefs.isEnabled(id)) {
					handleEnable(player, false);
				} else {
					handleEnable(player, true);
				}
			}
			case "help", "?" -> sendUsage(player);
			default -> {
				if (args.length >= 1 && !isKnownSub(sub)) {
					handleSetName(player, prependNameVerb(args));
				} else {
					sendUsage(player);
				}
			}
		}
	}

	private void handleSetName(Player player, String[] args) {
		if (args.length < 2) {
			player.sendMessage(Component.text(
				"请设置称呼：/speak name <称呼>（最多 " + PlayerSpeakPrefs.MAX_NICK_LENGTH + " 字）",
				NamedTextColor.YELLOW
			));
			return;
		}
		String raw = String.join(" ", Arrays.copyOfRange(args, 1, args.length));
		try {
			String nick = prefs.setNickname(player.getUniqueId(), raw);
			forwarder.syncAliasAsync(player.getUsername(), nick);
			player.sendMessage(Component.text(
				"称呼已设为「" + nick + "」（已同步到网页）。再用 /speak on 开启语音播报。",
				NamedTextColor.GREEN
			));
		} catch (IllegalArgumentException ex) {
			String msg = switch (ex.getMessage() == null ? "" : ex.getMessage()) {
				case "too_long" -> "称呼太长，最多 " + PlayerSpeakPrefs.MAX_NICK_LENGTH + " 个字";
				default -> "称呼无效，请换一个不含特殊符号的短名称";
			};
			player.sendMessage(Component.text(msg, NamedTextColor.RED));
		}
	}

	private void handleEnable(Player player, boolean on) {
		UUID id = player.getUniqueId();
		if (on && !prefs.hasNickname(id)) {
			player.sendMessage(Component.text(
				"首次开启前请先设置称呼：/speak name <你的称呼>",
				NamedTextColor.RED
			));
			return;
		}
		try {
			prefs.setEnabled(id, on);
		} catch (IllegalStateException ex) {
			player.sendMessage(Component.text(
				"首次开启前请先设置称呼：/speak name <你的称呼>",
				NamedTextColor.RED
			));
			return;
		}
		if (on) {
			String nick = prefs.getNickname(id).orElse("?");
			// Ensure web console has the mapping even if earlier sync failed.
			forwarder.syncAliasAsync(player.getUsername(), nick);
			player.sendMessage(Component.text(
				"语音播报已开启，将以「" + nick + "」朗读你的聊天",
				NamedTextColor.GREEN
			));
		} else {
			player.sendMessage(Component.text("语音播报已关闭", NamedTextColor.YELLOW));
		}
	}

	private void handleStatus(Player player) {
		UUID id = player.getUniqueId();
		boolean on = prefs.isEnabled(id);
		String nick = prefs.getNickname(id).orElse("（未设置）");
		player.sendMessage(Component.text(
			"语音：" + (on ? "开" : "关")
				+ " | 称呼：" + nick
				+ (prefs.hasNickname(id) ? "" : " → 请 /speak name <称呼>"),
			on && prefs.hasNickname(id) ? NamedTextColor.GREEN : NamedTextColor.GRAY
		));
	}

	private static void sendUsage(Player player) {
		player.sendMessage(Component.text(
			"用法: /speak name <称呼> → /speak on | /speak off | /speak status",
			NamedTextColor.GRAY
		));
	}

	private static boolean isKnownSub(String sub) {
		return switch (sub) {
			case "on", "off", "enable", "disable", "true", "false", "1", "0",
				"status", "state", "toggle", "help", "?",
				"name", "nick", "nickname", "set", "称呼" -> true;
			default -> false;
		};
	}

	private static String[] prependNameVerb(String[] args) {
		String[] out = new String[args.length + 1];
		out[0] = "name";
		System.arraycopy(args, 0, out, 1, args.length);
		return out;
	}

	@Override
	public List<String> suggest(Invocation invocation) {
		String[] args = invocation.arguments();
		if (args.length <= 1) {
			String prefix = args.length == 1 ? args[0].toLowerCase(Locale.ROOT) : "";
			return List.of("name", "on", "off", "status", "toggle").stream()
				.filter(s -> s.startsWith(prefix))
				.toList();
		}
		return List.of();
	}

	@Override
	public boolean hasPermission(Invocation invocation) {
		return true;
	}
}

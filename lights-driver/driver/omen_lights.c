// SPDX-License-Identifier: GPL-2.0
/*
 * omen-lights - the four keyboard light zones of the HP OMEN 16-wf0xxx, and nothing else.
 *
 * /sys/devices/platform/omen-lights/
 *   colors  four colours, "rrggbb rrggbb rrggbb rrggbb": right, centre, left, WASD
 *   on      1 or 0, read only: this firmware accepts being told to switch the light and then
 *           ignores it, so only the keyboard's own light key can (tried on an 8BAB, 2026-12-17)
 *
 * It only uses the firmware's lighting calls. Hotkeys, fans and performance modes stay with hp_wmi,
 * which can be loaded at the same time: no WMI event handler is taken here.
 *
 * The calls are the ones in the hp-wmi "multicolor LED support" patch posted to
 * platform-driver-x86 in 2026 and in OmenLinux/omen-rgb-keyboard.
 */
#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt

#include <linux/acpi.h>
#include <linux/dmi.h>
#include <linux/hex.h>
#include <linux/ktime.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/sysfs.h>

#define BIOS_GUID	"5FB7F034-2C63-45E9-BE91-3D44E2C707E4"
#define SIGNATURE	0x55434553	/* "SECU" */

#define CMD_GAMING	0x20008
#define CMD_LIGHTS	0x20009
#define GET_KEYBOARD	0x2b		/* with CMD_GAMING; the rest go with CMD_LIGHTS */
#define GET_COLORS	0x02
#define SET_COLORS	0x03
#define GET_POWER	0x04
#define POWER_ON	0xe4

#define TABLE_SIZE	128
#define FIRST_COLOR	25		/* where the zones' colours start in the table */
#define ZONES		4
#define COLOR_BYTES	(ZONES * 3)

static bool look_only;
module_param(look_only, bool, 0444);
MODULE_PARM_DESC(look_only, "Only read what the keyboard says; refuse every change");

static struct platform_device *lights_dev;
static DEFINE_MUTEX(lights_lock);	/* guards table, and keeps a get and its set together */
static u8 table[TABLE_SIZE];		/* the firmware's colour table, as last read or written */

struct bios_args {
	u32 signature;
	u32 command;
	u32 type;
	u32 size;
	u8 data[TABLE_SIZE];
};

struct bios_reply {
	u32 signature;
	u32 code;
	u8 data[];
};

/* One call to the firmware. Returns how many bytes it answered with, or a negative error. */
static int bios_call(u32 command, u32 type, u8 *buf, size_t in_size, size_t out_size)
{
	struct acpi_buffer output = { ACPI_ALLOCATE_BUFFER, NULL };
	/* The method number says how large an answer fits: 1 none, 2 up to 4 bytes, 3 up to 128. */
	u32 method = out_size > 4 ? 3 : out_size ? 2 : 1;
	struct bios_reply *reply;
	struct acpi_buffer input;
	union acpi_object *obj;
	struct bios_args *args;
	acpi_status status;
	size_t got;
	int ret;

	if (in_size > TABLE_SIZE || out_size > TABLE_SIZE)
		return -EINVAL;

	args = kzalloc(sizeof(*args), GFP_KERNEL);
	if (!args)
		return -ENOMEM;
	args->signature = SIGNATURE;
	args->command = command;
	args->type = type;
	args->size = in_size;
	memcpy(args->data, buf, in_size);
	input.length = sizeof(*args);
	input.pointer = args;

	status = wmi_evaluate_method(BIOS_GUID, 0, method, &input, &output);
	kfree(args);
	if (ACPI_FAILURE(status))
		return -EIO;

	obj = output.pointer;
	if (!obj)
		return -EIO;
	if (obj->type != ACPI_TYPE_BUFFER || obj->buffer.length < sizeof(*reply)) {
		ret = -EIO;
		goto out;
	}
	reply = (struct bios_reply *)obj->buffer.pointer;
	if (reply->code) {
		pr_warn_ratelimited("the firmware refused call 0x%x/0x%x: 0x%x\n", command, type, reply->code);
		ret = -EIO;
		goto out;
	}
	got = min(obj->buffer.length - sizeof(*reply), out_size);
	memset(buf, 0, out_size);
	memcpy(buf, reply->data, got);
	ret = got;
out:
	kfree(obj);
	return ret;
}

/* Reads the colour table, which must at least reach the last zone. */
static int read_table(void)
{
	u8 fresh[TABLE_SIZE] = {};
	int ret = bios_call(CMD_LIGHTS, GET_COLORS, fresh, sizeof(fresh), sizeof(fresh));

	if (ret < 0)
		return ret;
	if (ret < FIRST_COLOR + COLOR_BYTES)
		return -EIO;
	memcpy(table, fresh, sizeof(table));
	return 0;
}

static ssize_t colors_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	const u8 *c = table + FIRST_COLOR;
	int ret;

	guard(mutex)(&lights_lock);
	ret = read_table();
	if (ret)
		return ret;
	return sysfs_emit(buf, "%*phN %*phN %*phN %*phN\n", 3, c, 3, c + 3, 3, c + 6, 3, c + 9);
}

static ssize_t colors_store(struct device *dev, struct device_attribute *attr, const char *buf, size_t count)
{
	u8 colors[COLOR_BYTES], next[TABLE_SIZE];
	int ret;

	if (look_only)
		return -EPERM;
	/* Exactly "rrggbb rrggbb rrggbb rrggbb", with or without a newline. */
	if (count == 28 && buf[27] == '\n')
		count = 27;
	if (count != 27)
		return -EINVAL;
	for (int zone = 0; zone < ZONES; zone++) {
		if (zone && buf[zone * 7 - 1] != ' ')
			return -EINVAL;
		if (hex2bin(colors + zone * 3, buf + zone * 7, 3))
			return -EINVAL;
	}

	guard(mutex)(&lights_lock);
	memcpy(next, table, sizeof(next));
	memcpy(next + FIRST_COLOR, colors, sizeof(colors));
	/* Asks for the table back, as HP's own calls do; without that some firmware ignores the change. */
	ret = bios_call(CMD_LIGHTS, SET_COLORS, next, sizeof(next), sizeof(next));
	if (ret < 0)
		return ret;
	memcpy(table + FIRST_COLOR, colors, sizeof(colors));
	return buf[count] == '\n' ? count + 1 : count;
}
static DEVICE_ATTR_RW(colors);

static ssize_t on_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	u8 state[4] = {};
	int ret;

	scoped_guard(mutex, &lights_lock)
		ret = bios_call(CMD_LIGHTS, GET_POWER, state, sizeof(state), sizeof(state));
	if (ret < 1)
		return ret ?: -EIO;
	return sysfs_emit(buf, "%d\n", state[0] == POWER_ON);
}

static DEVICE_ATTR_RO(on);

static struct attribute *lights_attrs[] = { &dev_attr_colors.attr, &dev_attr_on.attr, NULL };
ATTRIBUTE_GROUPS(lights);

static int lights_probe(struct platform_device *pdev)
{
	u8 keyboard[4] = {};
	ktime_t start;
	int ret;

	ret = bios_call(CMD_GAMING, GET_KEYBOARD, keyboard, sizeof(keyboard), sizeof(keyboard));
	if (ret < 1)
		return dev_err_probe(&pdev->dev, -ENODEV, "the firmware doesn't say what keyboard this is (%d)\n", ret);
	/* 1 and 2 are four zones, with and without a number pad; the others work differently. */
	if (keyboard[0] != 1 && keyboard[0] != 2)
		return dev_err_probe(&pdev->dev, -ENODEV, "keyboard type %u doesn't have four colour zones\n", keyboard[0]);

	start = ktime_get();
	ret = read_table();
	if (ret)
		return dev_err_probe(&pdev->dev, -ENODEV, "can't read the colours (%d)\n", ret);
	dev_info(&pdev->dev, "keyboard type %u, colours %*ph, read in %lld us%s\n", keyboard[0], COLOR_BYTES,
		 table + FIRST_COLOR, ktime_us_delta(ktime_get(), start), look_only ? ", looking only" : "");
	return 0;
}

static struct platform_driver lights_driver = {
	.driver = {
		.name = "omen-lights",
		.dev_groups = lights_groups,
	},
	.probe = lights_probe,
};

/* Only the model it was written and tested for: elsewhere the same calls may mean something else. */
static const struct dmi_system_id lights_models[] = {
	{ .matches = { DMI_EXACT_MATCH(DMI_BOARD_VENDOR, "HP"), DMI_EXACT_MATCH(DMI_BOARD_NAME, "8BAB") } },
	{}
};
MODULE_DEVICE_TABLE(dmi, lights_models);

static int __init lights_init(void)
{
	int ret;

	if (!dmi_check_system(lights_models) || !wmi_has_guid(BIOS_GUID))
		return -ENODEV;
	ret = platform_driver_register(&lights_driver);
	if (ret)
		return ret;
	lights_dev = platform_device_register_simple("omen-lights", PLATFORM_DEVID_NONE, NULL, 0);
	if (IS_ERR(lights_dev)) {
		platform_driver_unregister(&lights_driver);
		return PTR_ERR(lights_dev);
	}
	return 0;
}
module_init(lights_init);

static void __exit lights_exit(void)
{
	platform_device_unregister(lights_dev);
	platform_driver_unregister(&lights_driver);
}
module_exit(lights_exit);

MODULE_DESCRIPTION("Keyboard light zones of the HP OMEN 16-wf0xxx");
MODULE_LICENSE("GPL");

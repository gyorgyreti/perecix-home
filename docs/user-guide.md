# Perecix Home – User guide

[Magyar változat](user-guide.hu.md)

Nov 23, 2026

## Before you start

This guide starts with the first Perecix Home Pi in your hands, plugged into the socket. In about 10 minutes Perecix Home will be running on your home Wi-Fi, and you can control your home from a phone or a browser.

What you will need:

- a phone or laptop with Wi-Fi and a browser;
- the name and password of your home Wi-Fi;
- an email address and a password for your own Perecix Home account.

The first Pi becomes the **central**: it holds your home together. Every Pi installed later becomes a **controller**, but any controller can become the central at any time. The central is a role, not a special machine, so you don't have to take extra care of it.

## Setting up the first Pi

The Pi first makes a Wi-Fi network of its own. You connect to it and give it your home Wi-Fi, then it moves over to the home network.

1. **Switch it on.** Plug in the Pi's power supply. In 1–2 minutes a new Wi-Fi network named `GeorgeHome-XXXX` appears, where XXXX is the code on the Pi's label.
2. **Connect to it.** Choose this network in the Wi-Fi settings of your phone or laptop. The password is on the Pi's label, next to "Wi-Fi password".
3. **Open the installer.** After connecting, the installer usually opens by itself. If it doesn't, type `http://192.168.4.1` into the browser. If the phone says "this network has no internet", choose to keep the connection.
4. **Give it the home Wi-Fi.** Choose it from the list and type its password. The Pi tries the connection before saving, and tells you if the password is wrong or the network has no internet.
5. **Create your account.** Give your home a name, then your email address and a password. This is the home's first **admin** account: later you can give access to the rest of the family.
6. **Note where to find it.** At the end the installer shows where you can reach Perecix Home from now on, with a QR code. Bookmark it, or add it to your phone's home screen.
7. **Switch back to the home Wi-Fi.** The Pi now turns its own Wi-Fi off and connects to the home network. Your phone usually returns to the home Wi-Fi by itself; if not, choose it by hand. Open the address from step 6 and sign in.

**If something goes wrong:** if the Pi can't connect to the home Wi-Fi within 2 minutes, it starts its own `GeorgeHome-XXXX` network again, so you can begin again from step 2. If you change the router or the Wi-Fi password later, the Pi returns to its own network in the same way, and you can give the new details.

## Reaching it from outside your home

> Editor's note: the domain and the pricing are still open questions; the live domain goes in the place of `<domain>`.

At home Perecix Home works over the home Wi-Fi, without internet too. To reach it over mobile data or from somewhere else, turn remote access on.

1. Open the **Admin → Remote access** page.
2. Press **Turn on**. The Pi registers with the code on its label and gets a random address of its own, for example `https://k7m2x9q4w8r3t6p1.<domain>`.
3. Scan the **QR code** with your phone and put the address on the home screen. You don't have to remember the address, and you can use the same one at home.

Good to know:

- **There is nothing to set on the router.** The central itself makes an encrypted connection outwards, so it works even if your provider gives you no public IP address.
- **Nobody sees your traffic.** The encryption is between your browser and your own Pi; the relay server only passes the data on and can't read it.
- **The address says nothing about you.** It is random and belongs only to your home; it can't be changed, so nobody can take a similar one, and it can never go to somebody else.
- **The address stays when the central changes.** If another controller takes over the central's role, the address moves with it.
- **If the address got into the wrong hands,** press **New address**. The old one ends at once and for good, and nobody can ever get it again; bookmarks and the home screen icon have to be replaced.
- **You can turn it off at any time.** Perecix Home can then be reached only from home; when you turn it on again, you get the same address back.

## Sound in the other rooms: voice satellites

A voice satellite is a microphone with a speaker in another room. You add one on the **Admin → Voice satellites** page:

- **Trying it without a device:** "Simulated satellite". You give its room and type what you would say next to it, and the answer
  appears in the chat too. With two simulated satellites you can also see that only the nearer one answers a sentence.
- **A real satellite:** an ESPHome device with a microphone, by its address. If it has no key yet, the central gives it one; if it
  has, type that. Do the first pairing on your own trusted network. The central needs the "Hé, Perec" wake word
  and the Whisper add-on (today only on a central running on a Mac). Not tried on a real device yet.
- **Room:** a tag, the same as on the devices there. "Hé, Perec, turn on the lamp": the lamp of the satellite's
  room. For another room say its name, for the whole home say "everywhere".
- **Muting:** anybody can mute one or all of them in the header; a muted satellite sends no sound. It stays muted
  after a restart.
- **Security:** the sound goes to the central encrypted, and is not kept. A gate or a garage can't be opened from a voice satellite,
  and safety and baby features can't be started, whichever user's rights it works with.

## Updating Perecix Home

The **Admin → Update** page shows which version runs. The home looks for a new one every day, and a dot on the tab tells you when it has found one. It doesn't install anything by itself: you start it with the **Update** button.

- **What happens meanwhile:** the home stops for a few minutes. Your data and settings are kept. Don't unplug the machine; if the power does go out, the machine puts things right by itself afterwards.
- **If the new version doesn't work:** the machine goes back to the one before by itself, with the data from before the update, and the page tells you what the trouble was.
- **Without internet:** download the update file on a computer, copy it to a USB stick (not into a folder), plug the stick into the central, and press the **Look on the USB stick** button.

## If the central or a controller drops out

If a Pi drops out (a power cut, a pulled cable, a fault), a big red alert appears at the top of the home page. It shows the Pi's name and when it last reported. Until it is back, its devices can't be controlled and the rules running on it don't work either, so look at it as soon as you can: does it have power, and does it reach the network?

**If it is the central that drops out,** there is nothing to do if your home has at least three Pis. After a few seconds one of the controllers takes over the central's role. Meanwhile the top of the page says that the connection to the central is lost, then the page moves to the new central by itself, and you stay signed in. The users, permissions, scenes and rules are kept; the changes of the last second before the failure may be lost. The admin also gets a notification of which Pi took the role over and which one dropped out.

**If you have only one or two Pis,** the role can't be taken over automatically. Bring the failed Pi back, or press **Make this the central** on another controller's page.

**When the failed Pi comes back,** it reconnects by itself and works on as a controller, and the alert disappears. The central's role stays where it is now, and that is fine: it doesn't matter which Pi is the central.

### Any controller can be the central

As an admin you can set these on a controller's page, on the **Central role** card:

- **Standby central:** a controller with this on keeps getting a copy of the central's data, so it can take the role over when the central fails. By default every controller is a standby. The copy holds the users and the passwords too, so turn it off on a Pi that other people can get at.
- **Make this the central:** hands the central's role to this controller, for example to move or replace the present central. It takes a few seconds and no data is lost.
- **Download backup** (on the central's page): all the central's data in one file. Keep it in a safe place, because it holds passwords too.

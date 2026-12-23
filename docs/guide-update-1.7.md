# When a computer does not get the new CaramOS

*[Tiếng Việt](huong-dan-cap-nhat-1.7.md)*

CaramOS normally updates itself: it downloads a new version and installs it without asking you for anything. This page is for the few computers that need a hand. Every section opens with what you see on the screen, so find the one that looks like yours and follow it.

## Check which version you have

Open the Menu, type `Update Center` and start **CaramOS Update Center**. Give it a moment to check, then compare:

| You see | What to do |
|---|---|
| A new version and an **Update** button | Click **Update**. That is all. |
| **CaramOS is up to date**, version 1.7 or later | You already have it. Sections 7 and 8 explain what happened to system files you had changed or deleted. |
| **CaramOS is up to date**, but the version is 1.6 or older | Section 1 |
| **Could not check for updates** | Section 2 |
| Some software is locked to its current version | Section 3 |
| The disk is almost full | Section 4 |
| The system drive is frozen | Section 5 |

If the computer was off for a long time, let it run for half an hour first. It often updates on its own in that time.

Part of the new version installs the next time the computer starts, before the login screen. On some computers this takes about ten minutes. It happens only once; please leave the computer on until it has finished.

## 1. "Up to date", but still on 1.6 or older

**What you see:** the Update Center says **CaramOS is up to date** and shows version 1.6 or older.

The CaramOS update source is probably turned off, so the computer never hears about new versions. If the window has a button named **Turn the CaramOS update source on**, click it and you are done. If not, turn the source on by hand; it takes about two minutes:

1. Open the Menu, type `Software Sources` and start it. Enter your login password when asked.
2. Click **PPAs** on the left.
3. Find the line `vietnamlinuxfamily/caram-os` and tick its box in the **Enabled** column.

   ![Software Sources, PPAs page. The Enabled box of vietnamlinuxfamily/caram-os is empty.](images/huong-dan-cap-nhat-1.7/software-sources-off.png)

4. A green button, **Click here to update the APT cache**, appears at the bottom right. Click it, wait until it disappears, then close the window.

   ![The same window with the box ticked and the green button at the bottom right.](images/huong-dan-cap-nhat-1.7/software-sources-on.png)

5. Open **CaramOS Update Center** again and click **Update**.

On many computers the box looks empty even though the source is on. Tick it anyway; it does no harm. If it is ticked already, the source is on and section 3 is the one to read.

If the line `vietnamlinuxfamily/caram-os` is not in the list at all, the source was removed. Follow "The update source was removed" in section 2.

Still the same answer afterwards? A new version reaches computers in groups, and yours may not have had its turn. Wait a few days, or see section 6 if you would rather have it now.

## 2. The computer could not check for updates

**What you see:** the Update Center says **Could not check for updates**.

There are three things to look at, in this order.

**The network.** Open any web site. If it does not load, reconnect, then click **Try again**.

**The update source was removed.** Open **Software Sources** and click **PPAs**, as in section 1. If `vietnamlinuxfamily/caram-os` is listed, go on to the next point. If it is missing, close the window, copy the whole command below, paste it into a terminal (section 9 shows how) and press Enter:

```
printf 'Types: deb\nURIs: https://ppa.launchpadcontent.net/vietnamlinuxfamily/caram-os/ubuntu\nSuites: noble\nComponents: main\nSigned-By: /usr/share/keyrings/caramos-archive-keyring.gpg\n' | sudo tee /etc/apt/sources.list.d/caramos-ppa.sources
```

The terminal prints five lines, starting with `Types: deb`, and the source is back. Open the Update Center again and click **Update**.

Please do not use the **Add** button in Software Sources for this. It creates a second source that differs from the one CaramOS ships. If both ever end up on the same computer they contradict each other, and nothing on it can update any more.

**CaramOS itself is locked to an old version.** If the network and the source are fine, see section 3.

## 3. Something is locked to its current version

**What you see:** the Update Center names software that is locked to its current version. Some computers say nothing and simply never get a new version: there, the updater itself, `caramos-ota`, is locked.

Somebody once did this on purpose with the command `apt-mark hold`. If another person looks after the computer, ask them before you change it.

1. Open a terminal (section 9) and list what is locked:

   ```
   apt-mark showhold
   ```

   No output means nothing is locked.

2. If `caramos-ota` is in the list, unlock it:

   ```
   sudo apt-mark unhold caramos-ota
   ```

   If the Update Center named something else, unlock that in the same way, with its name instead of `caramos-ota`. Anything else can stay locked; it does not get in the way.

3. Open **CaramOS Update Center** again and click **Update**.

From 1.7 on, CaramOS is made of packages whose names begin with `caramos-`. If you lock one of them, it stays at its old version until you unlock it.

## 4. The disk is almost full

**What you see:** the Update Center says the disk is almost full, or that the update needs more free space.

Clear out your Downloads folder, then empty the Trash: files in the Trash still take up room. To find out what is using the space, open the Menu and type `Disk Usage Analyzer`.

Then click **Update**, or just leave it. The computer checks once a day and installs the update as soon as there is room.

If the message mentions `/boot`, that is a separate part of the disk that the computer starts from. Do not delete anything there yourself, because one wrong file can keep the computer from starting. Click **Ask for help** and we will go through it with you.

## 5. A lab with frozen system drives

**What you see:** the Update Center says the system drive is frozen, so the computer does not update by itself. Or the update worked, and the old version was back after a restart.

A frozen computer returns to the same state at every start, which also throws away any update. Try one computer first:

1. Turn freezing off. With CaramOS Business, do it on the admin machine: **Shared machines**, then switch off **Freeze the machines**. If the lab freezes its drives some other way, undo it the way it was set up.
2. Restart that computer.
3. Open **CaramOS Update Center** and click **Update**. When it has finished, restart again and wait for the login screen.
4. Open the Update Center once more. It should say **CaramOS is up to date**, with version 1.7 or later.
5. Turn freezing back on and restart.

Use it for a few days, then do the others.

For a room full of identical computers a new disk image is quicker: update one computer as above, make an image of it and copy that to the rest. With CaramOS Business, open it on the computer you copy from and choose **Prepare a disk image…** before you make the image.

The **Maintenance time** of CaramOS Business takes care of security updates and apps, but you cannot count on it to install a new CaramOS version. Turning freezing off is the sure way.

## 6. Getting the new version early

**What you see:** we have announced a new CaramOS, and your Update Center still says **CaramOS is up to date**.

New versions go to a small number of computers first and to everyone once those run well. If you would like to be one of the first and help us test:

1. Copy your important files somewhere else, and plug a laptop into its charger.
2. Open a terminal (section 9) and run these two commands, one after the other:

   ```
   sudo apt update
   sudo apt install caramos-ota
   ```

3. Open **CaramOS Update Center** and click **Update**. If it asks for a restart, restart right away.
4. After a few days, tell us how it went in **Feedback & Help**. "Everything works" helps us too.

Sometimes we stop a version because we found a problem in it. In that case **Update** does not install it, and your computer gets the corrected version when it is out.

## 7. System files you had changed

**What you see:** the computer runs CaramOS 1.7, and `/etc` has new files ending in `.dpkg-dist`. Or icons, pointers or fonts that you had replaced in the system folders look like CaramOS again.

Your pictures, your documents and the apps you installed are untouched. This section is only about system files, for people who edited them. Your changes are kept, in one of three ways:

| You had changed | The computer uses | Where the other copy is |
|---|---|---|
| A configuration file in `/etc` | Yours | The CaramOS one is next to it, with `.dpkg-dist` added to its name |
| A file in `/etc/dconf/db` or `/etc/skel` | Yours | The CaramOS one is in `/var/lib/caramos/set-aside` |
| Icons, pointers, fonts or themes in `/usr/share` | The CaramOS ones | Yours are in `/var/lib/caramos/set-aside/artwork.tar.xz` |

You do not have to do anything about them. To list them, open a terminal (section 9) and run:

```
sudo find /etc -name '*.dpkg-dist'
sudo ls -R /var/lib/caramos/set-aside
```

If the second command says there is no such folder, nothing had to be put away. When the changed icons, pointers, fonts and themes take up more than 50 MB, only their names are kept, in `artwork.txt`. Computers first installed with 1.3.3 or older can have these files even if you never changed anything, because CaramOS came with a different edition of the icons and the font then.

## 8. A file you had deleted from `/etc` is back

**What you see:** a file you once deleted from `/etc` is there again after the update to CaramOS 1.7. For example, a program you had removed from `/etc/xdg/autostart` starts at login again.

This happens once, because it is the first time CaramOS installs that file from a package. Delete it again and later versions leave it alone.

Files of the Vietnamese input method are the exception: if you had deleted them, they do not come back at all.

## 9. Using a terminal

A terminal is a window in which you type commands.

- Press **Ctrl+Alt+T** to open one.
- Copy a command from this page, click the terminal, press **Ctrl+Shift+V** to paste it and then **Enter**.
- Commands that begin with `sudo` ask for your login password. Nothing appears while you type it. Type it to the end and press **Enter**.
- If you are asked `Do you want to continue? [Y/n]`, press **Enter** to agree.

## 10. Still stuck

If the Update Center shows **Ask for help**, click it. The update log goes along with your message, so we can see where the computer got stuck. Without that button, open **Feedback & Help** from the Menu and tell us which version you have, what the Update Center says and how far you got. We answer right there.

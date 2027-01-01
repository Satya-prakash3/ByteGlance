# Public launch plan

## Choose a public name

**TrafficPerch** is the first choice. It suggests a small overlay that sits on your desktop and shows live traffic. **LinkLedge** is a backup. Initial web searches for both names and their spaced variants surfaced no obvious competing network monitor. Drop **RatePerch** because [an existing project uses that name](https://rateperch.com/about).

Before adopting TrafficPerch, check exact and similar names in GitHub, app stores, package registries, and trademark databases for the markets where you plan to distribute. Check the handle or domain you want before paying for it. The initial search is a naming screen. Trademark and domain availability still need confirmation. [Trademark search guidance](https://www.uspto.gov/trademarks/search/comprehensive-clearance-search-similar-trademarks)

Use this description on the repository and in launch posts:

> TrafficPerch is a small desktop overlay that shows live upload and download speeds on Windows and Linux. Open Traffic History to see recent activity.

## Deploy through GitHub

1. Confirm the public name and choose an explicit source license. Review the distribution terms for bundled dependencies before uploading binaries. [Qt licensing](https://doc.qt.io/qt-6/licensing.html)
2. Update the visible name in the app, installer, desktop launcher, README, and screenshots. Decide separately whether internal package names and the repository URL need to change. Verify settings and launch at login if changing the app identity or installer registration.
3. Follow the [release guide](releases.md) and [build guide](build.md). Build from the release commit and test the actual Windows and Linux artifacts. Record the OS versions and architectures tested.
4. Create a draft GitHub release. Attach the Windows installer and Linux package, add install instructions and known limitations, and check the download links before publishing. Put a **Download latest release** link and screenshot near the top of the README. [GitHub Releases](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)
5. Use the repository as the public home first. If you later want a screenshot and documentation site, GitHub Pages can host it at `<owner>.github.io/<repo>/` without a custom domain. [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

## Promote the app

- **Launch week.** Record a 20–30 second demo showing the overlay during a download and the Traffic History view. Share it with the official release link on your own accounts or YouTube. Use the same name, description, and screenshot across channels.
- **Find people with the problem.** Share a useful example with Linux desktop or Windows utility communities, including relevant Reddit communities where their rules permit it. Disclose that you built it. A focused post about checking a slow download gives readers a reason to try the app. [Reddit community guidance](https://support.reddithelp.com/hc/en-us/articles/28012014962580-How-do-I-keep-spam-out-of-my-community)
- **Share with developers.** Consider a Show HN once anyone can download and try the build. Link to the repository or release and describe what feedback you want. [Show HN guidelines](https://news.ycombinator.com/showhn.html)
- **Review after 30 days.** Record downloads by platform, installation reports, recurring feature requests, and sponsor signups. Use those signals to decide which distribution channel and improvements deserve more time.

## Start earning

Apply for GitHub Sponsors and add the repository Sponsor button after the profile goes live. Offer one optional tier, such as **$3/month to support maintenance and installer testing**. [GitHub Sponsors](https://docs.github.com/en/sponsors/getting-started-with-github-sponsors/about-github-sponsors)

Start with a zero paid advertising budget. Buying ads costs money. Hosting ads earns revenue from an audience you already attract. Revisit display ads once a site with original guides has steady traffic. Confirm that the host allows your intended use, then review the ad network's eligibility, placement, privacy, and consent requirements. [AdSense eligibility](https://support.google.com/adsense/answer/9724) · [AdSense program policies](https://support.google.com/adsense/answer/48182)

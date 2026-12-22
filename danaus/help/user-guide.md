# Danaus user guide

Danaus turns a QGIS project into a scrolling story map. The story is one file that opens on any
phone or laptop, with or without internet.

## Your first story

1. Open a project that has some layers. To practise, choose **Open practice project** in the
   Danaus menu.
2. Click the Danaus button on the toolbar. The panel opens on the right.
3. Click **Make my story**. Danaus suggests chapters from your layers, works out the mood of each
   place from your data, and can write a draft with AI. To write it yourself instead, zoom the map
   to a place and click **Add chapter**.
4. Read every chapter. To change one, select it and choose **Edit…**. AI text is a draft until you
   accept it, and drafts are never published.
5. Click **Publish**, then **Save my story**. Open the file to see what your readers will see.

You can undo any change to the story: use **Undo** in the **More** menu.

## Layer roles

A role tells Danaus what a layer is for: Boundary, Zone, Points, Route, Lines or Background. Themes
use roles to style your map. Danaus suggests a role for each layer, and you can change it in
**Layer roles**. You can also colour points by a field, such as the status of a well.

If a layer looks like it shows people or safe places, Danaus warns you. Take the warning seriously:
a point on a map can lead someone to a door.

## Themes and layouts

Open **Themes** and click a picture. Your story and your map change together, and one **Undo**
takes it back. **Restore my styles** gives your layers their old look.

| Theme | Good for |
| --- | --- |
| AFINA Classic | Most stories, with a chapter sidebar |
| Story Arc | Stories led by feeling, with a mood line across the top |
| Survey | Technical reports, with numbered chapters and a findings box |
| Have Your Say | Consultations, with big text and a comment form |

**Story layout** changes how the story moves: Sidebar, Cinematic, Report, Before and after,
Timeline or Field tour. **Make a theme…** lets you choose your own colours and fonts.

## Chapters

Each chapter has a map view, text, and room for a photo and sound.

- **Map:** zoom and turn layers on or off, then click **Recapture the map view**.
- **Photo:** always fill in **Alt text**. It says what the photo shows, for people who can't see it.
- **Before and after:** save two map themes in QGIS, then choose them in the chapter's **Map** tab.
- **Sound:** record your voice, import a file, or choose from the library. The narration script
  becomes the captions.

Keep photos and sounds in the same folder as your project. Then you can move or share the whole
folder and everything still opens.

## Moods

Danaus can work out a chapter's mood from your data, such as the distance to a clinic or the
change in tree cover. Choose what to measure in **More > Mood drivers…**. The mood changes the
story's colour and feel, never the numbers. **Why this mood?** shows the reasons, and you can set
the mood yourself.

## Check field data

**More > Check field data…** opens a survey from KoboToolbox or ODK Central (CSV), or from QField
(GeoPackage). It looks for:

- rows with no location, or with latitude and longitude swapped
- repeated rows and test rows
- points outside your boundary.

Fix each one with a click, or keep it if it's right. You can type a location as the paper form has
it, such as S 18° 30.000. **Save clean layer…** makes a new file. Your survey file is never changed.

If your form asks for photo consent and the answer is no, Danaus will not publish that photo.

## Routes from points

**More > Make a route from points…** joins points that have times into a route, and finds the
stops. If the points follow a person, tell Danaus: it hides the start and end, which could lead to
their home.

## Publish

Before you publish, **Can everyone read it?** checks your colours, captions and motion. **Fix it**
corrects a problem for you.

- **Save my story** makes one web page, or a zip folder for a website.
- **Save as PDF…** makes a report with one page for each chapter.
- **Get a link…** puts the story online through an AFINA account.

Saving and exporting are always free and work offline.

## AI writing

AI is optional. To use it, add your own Anthropic API key in **More > Settings…**. The key is kept in the
QGIS Authentication Manager, not in your project. Before Danaus sends anything, it shows you what
will be sent and about how much it costs.

Check every fact in a draft. AI can be wrong with great confidence.

## Partner reporting

If you report to a lead organisation that uses Danaus, choose **More > Partner reporting…**. Sign in
with the code sent to your email, fill in the template, and look through everything that will be
sent. Nothing leaves your computer until you press **Submit**.

## If something goes wrong

- **A chapter has no map view.** The project has no coordinate system. Choose one in **Project >
  Properties > CRS**, then recapture the view.
- **A photo is refused.** The survey says its subject said no. Choose another photo.
- **The file is large.** Use pictures of your maps, leave out sound, or use fewer photos.
- **The preview shows only a map.** Some QGIS versions can't show web pages. Choose **Preview in
  browser** in the **More** menu.
- **An online window says it isn't open yet.** AFINA's online services haven't started. Everything
  on your computer still works.

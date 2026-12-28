# Staylens

Run the site from the `review-insight-engine` root in PowerShell using the project's Python 3.12 environment.

```powershell
.\.venv312\Scripts\python.exe -m app.app
```

Open [Staylens](http://127.0.0.1:5000/). Search for a hotel or city, confirm the property’s location, and select a result. The local server processes one hotel at a time. You can return to a running or finished analysis from **Recent reports**. Keep the server running while it works.

The Crown Towers Sydney link opens real results from the existing `crown_towers_sydney_aspect_reviews.csv` and `crown_towers_sydney_sentiment_topics.csv` files in `scr/data/processed`. **Refresh reviews** starts a fresh Google Travel collection. Staylens stores finished live reports and the web worker's spell cache in `app/instance/`.

## Local dependencies

The existing project environment includes Flask, pandas, the NLP dependencies and Playwright. If a new environment lacks Playwright or Chromium, install both with the same Python interpreter.

```powershell
.\.venv312\Scripts\python.exe -m pip install playwright
.\.venv312\Scripts\python.exe -m playwright install chromium
```

Live property lookup and review collection need internet access to Google Travel. The crawler can only collect written comments Google makes available. Searches can take a few seconds. A full analysis of a large property can take several minutes.

The analysis uses the project's English spaCy model `en_core_web_sm`, the local BERT tokenizer cache for `bert-base-uncased`, and these trained models.

- `scr/models/aspect_model.pickle`
- `scr/models/pickles/bert_rating.pkl`
- `scr/models/Qwen/Qwen3-0.6B/`

The default run collects all accessible written reviews. For a shorter local test, set `$env:STAYLENS_REVIEW_LIMIT = '8'` before starting the server. The dashboard marks limited reports as samples. Set the variable to `'0'` and restart for the full run.

## Reading the report

The overall score and sentiment use predicted ratings for category excerpts. Each review can contribute to several categories. Four and five stars count as positive, three as neutral, and one and two as negative. Topic counts show how many distinct reviews mentioned the topic. The supporting excerpts are the guest text passed to the models. Source links point to the hotel listing and any external review providers the crawler found there.

<details>
<summary>Illustration credit and generation prompt</summary>

The built-in image generation tool created [the Riviera illustration](static/riviera.png) for the home page with the following prompt.

> Wide panoramic 16:9 landscape. Create a beautiful full-bleed illustration for the landing page background of a sophisticated hotel search site. No words or typography, no lettering, no marks or logos, no border. Vintage hand screen printed French Riviera railway travel poster meets sophisticated contemporary editorial illustration, painterly gouache textures, subtle paper grain and broken brush strokes, strongly composed shapes. Pure joy of a summer vacation on an Italian Riviera seaside. Very important composition: the entire TOP 55 percent and the whole middle of the image is quiet light creamy ivory sky with a subtle wash of pastel warm butter near the horizon and sparse pale apricot low clouds at edges. The horizon begins only at about 68 percent down the image. Central 60 percent width is perfectly clear serene empty pale vanilla sky all the way from the top right down to the horizon to allow text overlay later. Only two or three tiny distant gulls high above the coast, off to one side. Land and objects frame the scene at bottom left and bottom right. LOWER RIGHT corner is dominated by a gorgeous large salmon pink and pale apricot grand old riviera seaside hotel rising from a lush hillside, occupying rightmost 25 percent of frame. Terracotta tiled roofs, arched windows with dark turquoise shutters, wrought iron balconies and striped ochre awnings, a couple of slender curved green palm trees, warm sunlight, and masses of vermilion bougainvillea. On lower LEFT dark teal parasol pine tree on crag with clusters of rounded foliage and distant picturesque coastal village of cream and terracotta houses curling along a headland. In the lower central field: a deep turquoise sea bay with expressive patches of aqua, cobalt and sunlit cream on water, a graceful small white sailing boat with crisp triangular sails and several tiny white yachts further away. Faded misty blue mountains receding into distance. Foreground deep blue-green leaves and little orange blossoms frame the bottom corners. Charming, calm, sunlit and lush. Restrained, graphic and exquisite, authentic vintage color separations. NO text, NO sun disk, NO large clouds behind the empty area.

</details>

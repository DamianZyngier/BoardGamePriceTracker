import requests
from bs4 import BeautifulSoup
import re
from urllib.parse import urljoin
from typing import List

from src.config import settings
from src.logger import setup_logger
from src.models import PlanszeoDeal

logger = setup_logger(__name__)


class PlanszeoScraperError(RuntimeError):
    """Raised when Planszeo cannot be fetched or parsed reliably."""


class PlanszeoScraper:
    def __init__(self, session: requests.Session):
        self.session = session
        self.base_url = settings.PLANSZEO_BASE_URL
        self.deals_url = settings.PLANSZEO_DEALS_URL

    def get_deals(self, page_num: int) -> List[PlanszeoDeal]:
        """Scrape a single page of Planszeo deals."""
        url = f"{self.deals_url}?page={page_num}"
        logger.info(f"📄 Scraping page {page_num}: {url}")

        try:
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
        except requests.exceptions.RequestException as e:
            raise PlanszeoScraperError(
                f"Could not fetch Planszeo deals page {page_num}: {e}"
            ) from e

        soup = BeautifulSoup(resp.text, 'html.parser')
        game_items = [
            item for item in soup.select('article')
            if item.select_one('a[href^="/gry-planszowe/"]')
        ]
        logger.info(f"  📊 Found {len(game_items)} potential game items.")

        if not game_items:
            if page_num == 1:
                raise PlanszeoScraperError(
                    "No deal cards found on the first Planszeo page; "
                    "the page structure may have changed."
                )
            return []

        deals = []
        for item in game_items:
            try:
                game_link = item.select_one('a[href^="/gry-planszowe/"]')
                name = game_link.get_text(" ", strip=True)
                if not name:
                    raise ValueError("missing game name")

                price = None
                for price_span in item.select('span.tabular-nums'):
                    price_text = price_span.get_text(" ", strip=True)
                    match = re.search(r"([\d\s\u00a0.,]+)\s*zł", price_text, re.IGNORECASE)
                    if match:
                        normalized_price = re.sub(r"[\s\u00a0]", "", match.group(1))
                        price = float(normalized_price.replace(",", "."))
                        break
                if price is None:
                    raise ValueError("missing price")

                discount_span = item.select_one('span.bg-red-600')
                discount = discount_span.get_text(strip=True) if discount_span else '0%'

                game_type_span = item.select_one('div.group span.sr-only')
                game_type = (
                    game_type_span.get_text(strip=True)
                    if game_type_span
                    else 'Gra podstawowa'
                )

                deals.append(PlanszeoDeal(
                    nazwa=name,
                    cena=price,
                    obnizka=discount,
                    typ=game_type,
                    planszeo_url=urljoin(self.base_url, game_link['href']),
                ))
            except Exception as e:
                raise PlanszeoScraperError(
                    f"Could not parse a deal on Planszeo page {page_num}: {e}"
                ) from e
        
        return deals

    def get_details(self, deal: PlanszeoDeal) -> PlanszeoDeal:
        """Enriches the deal with BGG link, Planszeo rank, rating, and rating count."""
        logger.info(f"    🛒 Visiting {deal.planszeo_url} for Planszeo details...")
        try:
            resp = self.session.get(str(deal.planszeo_url), timeout=10)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, 'html.parser')

            bgg_link = None
            bgg_a = soup.find('a', href=re.compile(r'boardgamegeek.com/boardgame/'))
            if bgg_a and 'href' in bgg_a.attrs:
                bgg_link = bgg_a['href']
            
            deal.bgg_url = bgg_link
            
            rank_div = soup.find('div', class_='inline-flex items-center rounded-md bg-gray-purple-800/20 px-2 py-1 text-lg font-bold text-gray-purple-800 ring-1 ring-inset ring-gray-purple-800/50')
            if rank_div:
                rank_text = rank_div.find('div').get_text(strip=True)
                if rank_text:
                    deal.planszeo_rank = int(rank_text.split('.')[0])

            rating_span = soup.find('span', class_='inline-flex items-center rounded-md bg-green-600/20 px-2 py-1 text-lg lg:text-xl font-bold text-green-600 ring-1 ring-inset ring-green-600/50')
            if rating_span:
                deal.planszeo_rating = float(rating_span.get_text(strip=True))

            if rating_span:
                rating_count_div = rating_span.find_parent('div').find_next_sibling('div', class_='text-xs')
                if rating_count_div:
                    rating_count_text = rating_count_div.get_text(strip=True).split(' ')[0]
                    if rating_count_text.isdigit():
                        deal.planszeo_rating_count = int(rating_count_text)

        except requests.exceptions.RequestException as e:
            logger.error(f"      Could not fetch Planszeo game details: {e}")
        except Exception as e:
            logger.error(f"      An error occurred while getting Planszeo game details: {e}")
        return deal

from unittest.mock import Mock

import pytest
import requests

from src.scraper import PlanszeoScraper, PlanszeoScraperError


def test_sync_aborts_when_scraper_fails():
    from src.main import BoardGameTracker

    tracker = BoardGameTracker.__new__(BoardGameTracker)
    tracker.scraper = Mock()
    tracker.scraper.get_deals.side_effect = PlanszeoScraperError("scraper failed")
    tracker.last_checked_identifiers = set()

    with pytest.raises(PlanszeoScraperError, match="scraper failed"):
        tracker._scrape_new_deals(max_pages=10)


@pytest.fixture
def scraper():
    return PlanszeoScraper(Mock())


def response_with_html(html):
    response = Mock()
    response.text = html
    response.raise_for_status.return_value = None
    return response


def test_get_deals_parses_current_planszeo_card_markup(scraper):
    scraper.session.get.return_value = response_with_html("""
        <article>
          <div class="flex flex-col gap-2.5 p-3 lg:hidden">
            <a href="/gry-planszowe/testowa-gra">Testowa gra</a>
            <div class="group"><span class="sr-only">Dodatek</span></div>
            <span class="bg-red-600">-30%</span>
            <span class="font-extrabold tabular-nums">59,95 zł</span>
          </div>
        </article>
    """)

    deals = scraper.get_deals(1)

    assert len(deals) == 1
    assert deals[0].nazwa == "Testowa gra"
    assert deals[0].cena == 59.95
    assert deals[0].obnizka == "-30%"
    assert deals[0].typ == "Dodatek"
    assert str(deals[0].planszeo_url) == "https://planszeo.pl/gry-planszowe/testowa-gra"
    scraper.session.get.assert_called_once_with(
        "https://planszeo.pl/okazje?page=1",
        timeout=30,
    )


def test_get_deals_fails_if_first_page_has_no_cards(scraper):
    scraper.session.get.return_value = response_with_html("<html><body>Unexpected page</body></html>")

    with pytest.raises(PlanszeoScraperError, match="first Planszeo page"):
        scraper.get_deals(1)


def test_get_deals_returns_empty_for_a_later_page_without_cards(scraper):
    scraper.session.get.return_value = response_with_html("<html><body>No more deals</body></html>")

    assert scraper.get_deals(2) == []


def test_get_deals_fails_on_request_error(scraper):
    scraper.session.get.side_effect = requests.ConnectionError("connection failed")

    with pytest.raises(PlanszeoScraperError, match="Could not fetch Planszeo deals page 1"):
        scraper.get_deals(1)


def test_get_deals_fails_when_a_card_cannot_be_parsed(scraper):
    scraper.session.get.return_value = response_with_html("""
        <article>
          <a href="/gry-planszowe/testowa-gra">Testowa gra</a>
        </article>
    """)

    with pytest.raises(PlanszeoScraperError, match="Could not parse a deal"):
        scraper.get_deals(1)

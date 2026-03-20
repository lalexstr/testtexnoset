#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import logging
import sys
import time
import argparse
import traceback
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    NoSuchElementException,
    StaleElementReferenceException,
    WebDriverException,
    ElementClickInterceptedException,
)

LOG_FILE = "texnoset_monitor.log"

# Настраиваем логгер один раз с нужным уровнем и форматом
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s  [%(name)s]",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger("TexnosetMonitor")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Тесты texnoset.ru — корзина и сравнение")
    parser.add_argument("--url", required=True, help="URL страницы товара")
    parser.add_argument("--second-url", default=None, help="Вторая ссылка — только добавить в сравнение")
    parser.add_argument("--no-add-to-cart", action="store_true", help="Не пытаться добавлять в корзину")
    return parser.parse_args()


def create_driver():
    try:
        driver = webdriver.Safari()
        driver.set_page_load_timeout(45)
        driver.implicitly_wait(2.5)
        logger.info("Safari успешно запущен")
        return driver
    except Exception as e:
        logger.critical("Не удалось запустить Safari", exc_info=True)
        sys.exit(1)


def wait_for_element(driver, by, value, timeout=15, condition=EC.presence_of_element_located):
    try:
        return WebDriverWait(driver, timeout).until(condition((by, value)))
    except TimeoutException:
        logger.warning(f"Таймаут ожидания элемента {by} = {value!r} (timeout={timeout}с)")
        raise
    except Exception as e:
        logger.exception(f"Неожиданная ошибка при ожидании элемента {by} = {value!r}")
        raise


def is_product_available(driver):
    try:
        btn = wait_for_element(
            driver,
            By.CSS_SELECTOR,
            "button.add-cart-counter__btn",
            timeout=12,
            condition=EC.element_to_be_clickable
        )
        label_text = btn.find_element(By.CSS_SELECTOR, ".add-cart-counter__btn-label").text.strip().lower()
        if "в корзину" in label_text:
            logger.info("Кнопка 'Добавить в корзину' активна → товар считается доступным")
            return True
    except TimeoutException:
        logger.info("Кнопка добавления в корзину не найдена / не кликабельна")
    except Exception as e:
        logger.exception("Ошибка при проверке доступности товара")

    try:
        page_text = driver.page_source.lower()
        if "нет в наличии" in page_text or "предзаказ" in page_text:
            logger.info("Обнаружен текст 'Нет в наличии' или 'Предзаказ'")
            return False
    except Exception as e:
        logger.exception("Ошибка при поиске текста отсутствия товара в page_source")

    logger.warning("Статус наличия товара не определён однозначно → считаем недоступным")
    return False


def get_cart_count(driver):
    selectors = [
        ".header__cart-count",
        ".cart-count",
        "[data-cart-count]",
        ".header__control--cart span:not(.empty)",
        ".cart-items-count",
    ]
    for sel in selectors:
        try:
            el = driver.find_element(By.CSS_SELECTOR, sel)
            text = el.text.strip()
            num = ''.join(c for c in text if c.isdigit())
            if num:
                return int(num)
        except:
            continue
    return 0


def add_to_cart(driver):
    try:
        initial = get_cart_count(driver)
        logger.info(f"Корзина до добавления: {initial} шт.")

        btn = wait_for_element(
            driver,
            By.CSS_SELECTOR,
            "button.add-cart-counter__btn",
            condition=EC.element_to_be_clickable
        )

        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'center'});", btn)
        time.sleep(0.5)

        btn.click()
        logger.info("Выполнен клик по кнопке 'Добавить в корзину'")

        time.sleep(1.2)

        for attempt in range(1, 11):
            current = get_cart_count(driver)
            if current > initial:
                logger.info(f"Успех! Корзина: {initial} → {current}")
                return True
            time.sleep(0.9)

        logger.warning("Счётчик корзины не изменился за 10 секунд")
        return False

    except Exception as e:
        logger.exception("Ошибка во время попытки добавить товар в корзину")
        return False


def add_to_compare(driver):
    try:
        compare_elem = wait_for_element(
            driver,
            By.CSS_SELECTOR,
            "div[data-compare-trigger]",
            timeout=10
        )

        classes = compare_elem.get_attribute("class") or ""
        if "compare-added" in classes:
            logger.info("Элемент уже имеет класс compare-added → уже в сравнении")
            return True

        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", compare_elem)
        time.sleep(0.4)

        compare_elem.click()
        logger.info("Кликнули по блоку сравнения")

        # ждём изменения класса
        WebDriverWait(driver, 7).until(
            lambda d: "compare-added" in d.find_element(By.CSS_SELECTOR, "div[data-compare-trigger]").get_attribute("class")
        )
        logger.info("Товар успешно добавлен в сравнение (появился класс compare-added)")
        return True

    except TimeoutException:
        logger.warning("Не дождались появления класса compare-added после клика")
    except Exception as e:
        logger.exception("Ошибка при попытке добавить товар в сравнение")

    return False


def process_product(driver, url, add_cart=True):
    logger.info(f"Начало обработки страницы: {url}")

    try:
        driver.get(url)
        wait_for_element(driver, By.TAG_NAME, "body", timeout=25)
        logger.info("Страница загружена")

        time.sleep(1.4)

        available = is_product_available(driver)

        if available and add_cart:
            success = add_to_cart(driver)
            if not success:
                logger.warning("Добавление в корзину не удалось")
        else:
            logger.info("Добавление в корзину пропущено")

        # Сравнение делаем всегда
        compare_success = add_to_compare(driver)
        if not compare_success:
            logger.warning("Добавление в сравнение не удалось")

    except Exception as e:
        logger.exception(f"Критическая ошибка при обработке товара {url}")


def main():
    args = parse_arguments()

    logger.info("═" * 60)
    logger.info("Запуск теста texnoset.ru")
    logger.info(f"Первый товар : {args.url}")
    if args.second_url:
        logger.info(f"Второй товар (только сравнение): {args.second_url}")
    logger.info(f"Добавлять в корзину: {not args.no_add_to_cart}")
    logger.info("═" * 60)

    driver = None
    try:
        driver = create_driver()

        # Первый товар — полный сценарий
        process_product(driver, args.url, add_cart=not args.no_add_to_cart)

        # Второй товар — только сравнение
        if args.second_url:
            logger.info("\nПереход ко второму товару (только сравнение)")
            process_product(driver, args.second_url, add_cart=False)

    except Exception as e:
        logger.critical("Глобальная ошибка в main()", exc_info=True)
    finally:
        if driver is not None:
            try:
                driver.quit()
                logger.info("Браузер закрыт")
            except Exception as e:
                logger.warning("Ошибка при закрытии браузера", exc_info=True)

    logger.info("Скрипт завершён")


if __name__ == "__main__":
    main()
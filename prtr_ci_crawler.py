import time
import pandas as pd
import os
import sys
import requests
import io
from datetime import datetime
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ================= 設定區 =================
# 您的 Google Sheet 公開連結
SHEET_URL = 'https://docs.google.com/spreadsheets/d/1IaC0Dy8fEGUwdpfNv-WWnQCAiXFcFRWMEGc5GlM2VZ4/edit?gid=0#gid=0'
TARGET_URL = 'https://prtr.moenv.gov.tw/deal.html'
OUTPUT_FILE = 'prtr_latest_results.csv'  # 固定檔名，方便比對
# ========================================

def get_companies_from_sheet(url):
    print(f"正在從 Google Sheets 讀取名單...")
    try:
        if '/edit' in url:
            csv_url = url.split('/edit')[0] + '/export?format=csv'
        else:
            csv_url = url + '/export?format=csv'
        
        response = requests.get(csv_url)
        df = pd.read_csv(io.StringIO(response.text))
        
        if '公司名稱' in df.columns:
            companies = df['公司名稱'].dropna().unique().tolist()
        else:
            companies = df.iloc[:, 0].dropna().unique().tolist()
            
        print(f"-> 讀取到 {len(companies)} 筆公司資料")
        return companies
    except Exception as e:
        print(f"讀取失敗: {e}")
        return []

def init_driver():
    print("正在啟動 GitHub Actions 專用瀏覽器...")
    options = uc.ChromeOptions()
    # 關鍵設定：在 Linux 伺服器上不使用 Sandbox
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    # 設定視窗大小，讓 Cloudflare 覺得這是正常的電腦
    options.add_argument('--window-size=1920,1080')
    
    # 注意：我們不使用 --headless，因為 Cloudflare 會秒殺 headless 模式
    # 我們將在 GitHub Actions 中使用 xvfb (虛擬螢幕) 來執行它
    
    driver = uc.Chrome(options=options, version_main=None)
    return driver

def crawl_company(driver, company_name):
    print(f"查詢：{company_name}")
    data_list = []
    
    try:
        # 確保在目標頁面
        if "prtr" not in driver.current_url:
            driver.get(TARGET_URL)
            time.sleep(3)

        # 尋找輸入框
        try:
            input_box = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "KeyWord"))
            )
        except:
            print("  -> 找不到輸入框 (可能被 Cloudflare 擋住)")
            # 嘗試重新整理
            driver.refresh()
            time.sleep(5)
            return []

        input_box.clear()
        input_box.send_keys(company_name)
        
        # 點擊查詢
        try:
            search_btn = driver.find_element(By.CSS_SELECTOR, "button.search-btn")
            driver.execute_script("arguments[0].click();", search_btn)
        except:
            # 備用按鈕找法
            btns = driver.find_elements(By.XPATH, "//button[contains(text(),'開始查詢')]")
            if btns:
                driver.execute_script("arguments[0].click();", btns[0])
        
        time.sleep(2) 
        
        # 檢查結果
        page_source = driver.page_source
        if "查無符合條件" in page_source or "無資料" in page_source:
            return []

        rows = driver.find_elements(By.CSS_SELECTOR, "table tbody tr")
        if not rows:
            time.sleep(2)
            rows = driver.find_elements(By.CSS_SELECTOR, "table tbody tr")
        
        if rows:
            print(f"  -> 找到 {len(rows)} 筆")
            for row in rows:
                cols = row.find_elements(By.TAG_NAME, "td")
                if len(cols) >= 6:
                    data_list.append({
                        "查詢關鍵字": company_name,
                        "裁處日期": cols[0].text.strip(),
                        "受處分者名稱": cols[1].text.strip(),
                        "違反法規": cols[2].text.strip(),
                        "違規事由": cols[4].text.strip(),
                        "裁處金額": cols[5].text.strip(),
                        "抓取時間": datetime.now().strftime("%Y-%m-%d %H:%M")
                    })
                
    except Exception as e:
        print(f"  -> 錯誤: {e}")
        
    return data_list

def main():
    companies = get_companies_from_sheet(SHEET_URL)
    if not companies:
        sys.exit(1)

    try:
        driver = init_driver()
    except Exception as e:
        print(f"瀏覽器啟動失敗: {e}")
        sys.exit(1)
    
    # 先前往網站一次，讓 Cloudflare 檢查
    try:
        driver.get(TARGET_URL)
        time.sleep(10) # 給予充足時間通過檢測
        title = driver.title
        print(f"目前網頁標題: {title}")
        if "Just a moment" in title:
            print("警告：似乎被 Cloudflare 攔截中...")
    except:
        pass

    all_results = []
    
    for company in companies:
        results = crawl_company(driver, company)
        if results:
            all_results.extend(results)
        time.sleep(3) # 禮貌性延遲
            
    driver.quit()
    
    # 存檔
    if all_results:
        df = pd.DataFrame(all_results)
        df.to_csv(OUTPUT_FILE, index=False, encoding='utf-8-sig')
        print(f"成功儲存 {len(df)} 筆資料至 {OUTPUT_FILE}")
    else:
        print("本次執行無資料，或全數被阻擋。")
        # 產生一個空檔案以免 CI 報錯
        with open(OUTPUT_FILE, 'w') as f:
            f.write("無資料或被阻擋")

if __name__ == "__main__":
    main()
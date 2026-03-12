from binance.client import Client
from datetime import datetime, timedelta
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
import os

# Binance API ve Gizli Anahtarınız
api_key = 'YOUR_API_KEY_HERE'
api_secret = 'YOUR_API_SECRET_HERE'

# Binance Client'ı başlat
client = Client(api_key, api_secret)

def get_historical_klines(symbol, interval, start_str, end_str=None):
    """Belirli bir sembol için tarihsel mum verilerini çeker."""
    klines = client.futures_historical_klines(symbol, interval, start_str, end_str)
    if klines:
        data = pd.DataFrame(klines, columns=['open_time', 'open', 'high', 'low', 'close', 'volume', 'close_time', 'quote_asset_volume', 'number_of_trades', 'taker_buy_base_asset_volume', 'taker_buy_quote_asset_volume', 'ignore'])
        data['open_time'] = pd.to_datetime(data['open_time'], unit='ms')
        data['close_time'] = pd.to_datetime(data['close_time'], unit='ms')
        data['open'] = pd.to_numeric(data['open'])
        data['high'] = pd.to_numeric(data['high'])
        data['low'] = pd.to_numeric(data['low'])
        data['close'] = pd.to_numeric(data['close'])
        data['volume'] = pd.to_numeric(data['volume'])
        return data
    else:
        return pd.DataFrame()

def calculate_rsi_improved(df, column="close", period=14):
    delta = df[column].diff()
    gain = (delta.where(delta > 0, 0)).fillna(0)
    loss = (-delta.where(delta < 0, 0)).fillna(0)

    average_gain = gain.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    average_loss = loss.ewm(alpha=1/period, min_periods=period, adjust=False).mean()

    rs = average_gain / average_loss
    rsi = 100 - (100 / (1 + rs))
    
    return rsi

def get_btc_rsi_at_date(symbol, date_str, interval='5m', period=14):
    date = datetime.strptime(date_str, "%d/%m/%Y %H.%M")
    end_time = date
    start_time = end_time - timedelta(minutes=1000 * 15)  # 1000 periods of 15 minutes before the end_time

    start_str = start_time.strftime('%Y-%m-%d %H:%M:%S')
    end_str = end_time.strftime('%Y-%m-%d %H:%M:%S')

    df = get_historical_klines(symbol, interval, start_str, end_str)
    
    if df.empty:
        print("No data found for the given time range.")
        return None

    df['rsi'] = calculate_rsi_improved(df, "close", period)
    
    # Belirtilen tarihe en yakın RSI değerini almak
    rsi_at_date = df.loc[df['close_time'] <= end_time, 'rsi'].iloc[-1]
    return rsi_at_date

def process_signal(line):
    parts = line.strip().split(" | ")
    entry_date_str = parts[1].split(" : ")[1]
    entry_timestamp = datetime.strptime(entry_date_str, "%d/%m/%Y %H.%M")
    sl_triggered = "SL GELDİ" in line
    tp_type = None
    if "DİREKT TP" in line:
        tp_type = "direct"
    elif "1.ORTALAMADAN SONRA TP" in line:
        tp_type = "first_avg"
    elif "2.ORTALAMADAN SONRA TP" in line:
        tp_type = "second_avg"

    try:
        # 15 dakikalık BTC RSI kontrolü
        rsi = get_btc_rsi_at_date("BTCUSDT", entry_date_str)

        if rsi is None:
            raise Exception(f"RSI not available for BTCUSDT")

        # RSI değeri 30'un altında ise pozisyona girmeyecek
        rsi_status = rsi > 70

        results = {
            "line": line,
            "rsi_status": rsi_status,
            "rsi": rsi,
            "tp_type": tp_type,
            "sl_triggered": sl_triggered
        }
        return results

    except Exception as e:
        with open("error_log.txt", "a") as error_log:
            error_log.write(f"Error processing signal {line.strip()}: {str(e)}\n")
        return {
            "line": line,
            "error": str(e)
        }

def process_signals(input_file, output_file):
    total_trades = 0
    entered_trades = 0
    sl = 0
    direct_tp = 0
    first_avg_tp = 0
    second_avg_tp = 0

    print("Reading input file")
    with open(input_file, "r", encoding="utf-8") as infile:
        lines = infile.readlines()

    with ThreadPoolExecutor(max_workers=7) as executor:
        futures = [executor.submit(process_signal, line) for line in lines]
        
        with open(output_file, "w", encoding="utf-8") as outfile:
            for future in as_completed(futures):
                result = future.result()
                
                if "error" in result:
                    error_line = f"{result['line'].strip()} | Hata: {result['error']}"
                    outfile.write(error_line + "\n")
                    print(error_line)
                    continue
                
                line = result["line"]
                rsi_status = result["rsi_status"]
                rsi = result["rsi"]
                tp_type = result["tp_type"]
                sl_triggered = result["sl_triggered"]
                
                total_trades += 1
                if rsi_status:
                    entered_trades += 1
                    if sl_triggered:
                        sl += 1
                    if tp_type == "direct":
                        direct_tp += 1
                    elif tp_type == "first_avg":
                        first_avg_tp += 1
                    elif tp_type == "second_avg":
                        second_avg_tp += 1
                    output_line = f"{line.strip()} | 15m BTC RSI: {rsi:.2f} (GİRİLDİ)"
                else:
                    output_line = f"{line.strip()} | 15m BTC RSI: {rsi:.2f} (GİRİLMEDİ)"
                outfile.write(output_line + "\n")
                print(output_line)
            
            # Toplamları dosyaya yaz
            outfile.write(f"\nTOPLAM İŞLEM SAYISI: {total_trades}\n")
            outfile.write(f"TOPLAM GİRİLEN İŞLEM: {entered_trades}\n")
            outfile.write(f"GİRİLEN İŞLEMLERDE TOPLAM SL SAYISI: {sl}\n")
            outfile.write(f"GİRİLEN İŞLEMLERDE DİREKT TP SAYISI: {direct_tp}\n")
            outfile.write(f"GİRİLEN İŞLEMLERDE 1.ORTALAMADAN SONRA TP SAYISI: {first_avg_tp}\n")
            outfile.write(f"GİRİLEN İŞLEMLERDE 2.ORTALAMADAN SONRA TP SAYISI: {second_avg_tp}\n")

# Dosya yolları
input_file = "input.txt"
output_file = "RSI-Filter.txt"

# İşlem sinyallerini işleyip sonuçları yaz
process_signals(input_file, output_file)

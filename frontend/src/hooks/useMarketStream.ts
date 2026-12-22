/** Manage the dashboard WebSocket connection and live market state. */

import { useEffect, useState } from "react";
import { isMarketStreamMessage } from "../types/market";
import type { ConnectionStatus, MarketPrice, MarketStats, Prediction, SystemHealth } from "../types/market";

export function useMarketStream() {
    const [price, setPrice] = useState<MarketPrice | null>(null);
    const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>("connecting");
    const [stats, setStats] = useState<MarketStats | null>(null);
    const [prediction, setPrediction] = useState<Prediction | null>(null);
    const [health, setHealth] = useState<SystemHealth | null>(null);

    useEffect(() => {
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        let socket: WebSocket;
        let retryTimer: number | undefined;
        let retryDelay = __DASHBOARD__.retry_ms;
        let active = true;

        function clearMarketData() {
            setPrice(null);
            setStats(null);
            setPrediction(null);
            setHealth(null);
        }

        function handleOpen() {
            if (!active) {
                return;
            }

            retryDelay = __DASHBOARD__.retry_ms;
            setConnectionStatus("connected");
            console.log("Market WebSocket connected");
        }

        function handleMessage(event: MessageEvent<string>) {
            if (!active) {
                return;
            }

            try {
                const message: unknown = JSON.parse(event.data);

                if (!isMarketStreamMessage(message)) {
                    return;
                }

                switch (message.type) {
                    case "market_price":
                        setPrice(message.data);
                        break;

                    case "market_stats":
                        setStats(message.data);
                        break;

                    case "prediction": {
                        const now = Date.now()
                        const start = Date.parse(message.data.prediction_time);
                        const end = Date.parse(message.data.horizon_end);

                        if (start <= now && now < end) {
                            setPrediction(message.data);
                        } else {
                            setPrediction(null);
                        }
                        break;
                    }

                    case "health":
                        setHealth(message.data);
                        break;

                    case "error":
                        switch (message.source) {
                            case "market_price":
                                setPrice(null);
                                break;

                            case "market_stats":
                                setStats(null);
                                break;

                            case "prediction":
                                setPrediction(null);
                                break;

                            case "health":
                                setHealth(null);
                                break;
                        }

                        break;
                }
            } catch (error) {
                console.error("Failed to process market message", error);
            }
        }

        function handleError() {
            if (!active) {
                return;
            }

            setConnectionStatus("error");
            clearMarketData();
            console.error("Market WebSocket error");
        }

        function handleClose() {
            if (!active) {
                return;
            }

            setConnectionStatus("disconnected");
            clearMarketData();
            retryTimer = window.setTimeout(connect, retryDelay);
            retryDelay = Math.min(retryDelay * 2, __DASHBOARD__.max_retry_ms);
        }

        function connect() {
            if (!active) {
                return;
            }

            setConnectionStatus("connecting");
            socket = new WebSocket(`${protocol}//${window.location.host}/ws/market`);
            socket.onopen = handleOpen;
            socket.onmessage = handleMessage;
            socket.onerror = handleError;
            socket.onclose = handleClose;
        }

        connect();

        return () => {
            active = false;
            window.clearTimeout(retryTimer);
            socket.close();
        };
    }, []);

    useEffect(() => {
        if (prediction === null) {
            return;
        }

        const expiresAt = Date.parse(prediction.horizon_end);
        const remainingTime = Math.max(0, expiresAt - Date.now());
        const timeoutID = window.setTimeout(() => {
            setPrediction(current => current === prediction ? null : current);
        }, remainingTime);

        return () => {
            window.clearTimeout(timeoutID);
        };
    }, [prediction]);

    return { price, stats, health, prediction, connectionStatus };
}
# app.py
import streamlit as st
import pickle
import requests
import os
import random
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry

# ------------------------------
# Page Configuration
# ------------------------------
st.set_page_config(
    page_title="Movie Flix Recommender",
    page_icon="🍿",
    layout="wide"
)

# ------------------------------
# Session State Initialization
# ------------------------------
if "history" not in st.session_state:
    st.session_state.history = []
if "mode" not in st.session_state:
    st.session_state.mode = None
if "selected_movie" not in st.session_state:
    st.session_state.selected_movie = None
if "random_movie" not in st.session_state:
    st.session_state.random_movie = None
if "wishlist" not in st.session_state:
    st.session_state.wishlist = []  # store movie_id

# Chatbot state
if "chat_history" not in st.session_state:
    # initialize with assistant greeting
    st.session_state.chat_history = [("bot", "Hey there! How can I help you today?")]
if "chat_open" not in st.session_state:
    st.session_state.chat_open = False

# ------------------------------
# Wishlist Persistence Functions (SYSTEM-SPECIFIC FIX)
# ------------------------------
# Note: True browser local storage requires custom components. 
# This uses a fixed file on the server for persistence across sessions.

os.makedirs("wishlist", exist_ok=True)
# Use a static file path for persistence across sessions (for a single-user system)
WISHLIST_FILE = "wishlist/persistent_wishlist.pkl" 

def load_wishlist():
    try:
        if os.path.exists(WISHLIST_FILE):
            with open(WISHLIST_FILE, "rb") as f:
                data = pickle.load(f)
                st.session_state.wishlist = data or []
        else:
            st.session_state.wishlist = []
    except Exception:
        st.session_state.wishlist = []

def save_wishlist():
    try:
        with open(WISHLIST_FILE, "wb") as f:
            pickle.dump(list(st.session_state.wishlist), f)
    except Exception:
        pass

# Ensure wishlist loaded for session
load_wishlist()

# ------------------------------
# Safe rerun function
# ------------------------------
def safe_rerun():
    try:
        st.experimental_rerun()
    except Exception:
        pass

# ------------------------------
# TMDB API Helper Functions
# ------------------------------
# Make sure you have secrets set:
# [tmdb]
# api_key = "YOUR_TMDB_KEY"
try:
    TMDB_API_KEY = st.secrets["tmdb"]["api_key"]
except Exception:
    TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "")  # fallback

def requests_retry_session(
    retries=5,
    backoff_factor=1,
    status_forcelist=(500, 502, 504),
    session=None,
):
    session = session or requests.Session()
    retry = Retry(
        total=retries,
        read=retries,
        connect=retries,
        backoff_factor=backoff_factor,
        status_forcelist=status_forcelist,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session

def fetch_poster(movie_id):
    try:
        if not TMDB_API_KEY:
            return None
        url = f"https://api.themoviedb.org/3/movie/{movie_id}?api_key={TMDB_API_KEY}"
        response = requests_retry_session().get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            poster_path = data.get("poster_path")
            if poster_path:
                return f"https://image.tmdb.org/t/p/w500{poster_path}"
    except:
        pass
    return None

def fetch_trailer(movie_id):
    try:
        if not TMDB_API_KEY:
            return None
        url = f"https://api.themoviedb.org/3/movie/{movie_id}/videos?api_key={TMDB_API_KEY}"
        response = requests_retry_session().get(url, timeout=10)
        if response.status_code == 200:
            for video in response.json().get("results", []):
                if video.get("type") == "Trailer" and video.get("site") == "YouTube":
                    return f"https://youtu.be/{video['key']}"
    except:
        pass
    return None

def get_movie_details(movie_id):
    try:
        if not TMDB_API_KEY:
            return None
        url = f"https://api.themoviedb.org/3/movie/{movie_id}?api_key={TMDB_API_KEY}&append_to_response=credits"
        response = requests_retry_session().get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            directors = [crew["name"] for crew in data.get("credits", {}).get("crew", []) if crew.get("job")=="Director"]
            cast = data.get("credits", {}).get("cast", [])[:5]
            cast_details = []
            for actor in cast:
                cast_details.append({
                    "name": actor.get("name"),
                    "character": actor.get("character"),
                    "profile": f"https://image.tmdb.org/t/p/w500{actor['profile_path']}" if actor.get("profile_path") else None
                })
            genres = ", ".join([g["name"] for g in data.get("genres", [])]) if data.get("genres") else "N/A"
            budget = f"${data.get('budget', 0):,}" if data.get("budget", 0)>0 else "N/A"
            revenue = f"${data.get('revenue', 0):,}" if data.get("revenue", 0)>0 else "N/A"
            available_in = ", ".join([lang.get("english_name", lang.get("name","")) for lang in data.get("spoken_languages", [])]) if data.get("spoken_languages") else "N/A"
            return {
                "rating": data.get("vote_average"),
                "vote_count": data.get("vote_count"),
                "release_date": data.get("release_date"),
                "runtime": data.get("runtime"),
                "tagline": data.get("tagline"),
                "overview": data.get("overview"),
                "director": ", ".join(directors) if directors else "N/A",
                "cast": cast_details,
                "genres": genres,
                "budget": budget,
                "revenue": revenue,
                "available_in": available_in,
            }
    except:
        pass
    return None

# ------------------------------
# Load movie data
# ------------------------------
# NOTE: These files must exist in the 'model_files' directory for the app to run.
try:
    movies = pickle.load(open("model_files/movie_list.pkl", "rb"))
    similarity = pickle.load(open("model_files/similarity.pkl", "rb"))
except FileNotFoundError:
    st.error("Error: Model files 'movie_list.pkl' or 'similarity.pkl' not found in 'model_files/' directory.")
    movies = None
    similarity = None
    
# Proceed only if model files are loaded
if movies is not None and similarity is not None:
    
    def recommend(movie):
        try:
            index = movies[movies["title"]==movie].index[0]
        except Exception:
            return []
        distances = sorted(list(enumerate(similarity[index])), reverse=True, key=lambda x: x[1])
        recommendations=[]
        for i in distances[1:6]:
            rec_movie_id = movies.iloc[i[0]].movie_id
            poster = fetch_poster(rec_movie_id)
            if poster:
                recommendations.append({
                    "title": movies.iloc[i[0]].title,
                    "poster": poster,
                    "movie_id": rec_movie_id,
                    "trailer": fetch_trailer(rec_movie_id)
                })
        return recommendations

    def get_random_movie():
        random_movie = movies.sample(1).iloc[0]
        return {
            "title": random_movie["title"],
            "poster": fetch_poster(random_movie["movie_id"]),
            "trailer": fetch_trailer(random_movie["movie_id"]),
            "movie_id": random_movie["movie_id"]
        }

    def update_history(movie_id):
        if not st.session_state.history or st.session_state.history[-1]!=movie_id:
            st.session_state.history.append(movie_id)
            if len(st.session_state.history)>5:
                st.session_state.history.pop(0)

    def get_trending_movies():
        try:
            if not TMDB_API_KEY:
                return []
            url=f"https://api.themoviedb.org/3/trending/movie/week?api_key={TMDB_API_KEY}"
            response=requests_retry_session().get(url,timeout=10)
            if response.status_code==200:
                data=response.json()
                trending=data.get("results",[])[:5]
                trending_list=[]
                for movie in trending:
                    trending_list.append({
                        "title": movie.get("title"),
                        "poster": f"https://image.tmdb.org/t/p/w500{movie.get('poster_path')}" if movie.get("poster_path") else None,
                        "movie_id": movie.get("id")
                    })
                return trending_list
            
        except:
            pass
        return []

    # ------------------------------
    # Wishlist Toggle
    # ------------------------------
    def toggle_wishlist_by_id(mid):
        if mid in st.session_state.wishlist:
            st.session_state.wishlist.remove(mid)
        else:
            st.session_state.wishlist.append(mid)
        save_wishlist()
        safe_rerun()

    # ------------------------------
    # Header
    # ------------------------------
    st.markdown("""
    <h1 style='text-align:center;color:#FF4B4B'>Let’s Find the Perfect Movie that Matches Your Vibe!🎬</h1>
    <p style='text-align:center;color:#7f8c8d'>Just pick a title and let us do the magic ✨</p>
    """,unsafe_allow_html=True)
    st.markdown("---")

    # ------------------------------
    # Trending
    # ------------------------------
    st.markdown("<h2 style='text-align:center;color:#FF4B4B'>🔥 Now Trending</h2>", unsafe_allow_html=True)
    trending_movies = get_trending_movies()
    if trending_movies:
        cols = st.columns(5)
        for idx, movie in enumerate(trending_movies):
            with cols[idx]:
                if movie.get("poster"):
                    st.image(movie["poster"], use_container_width=True)
                st.markdown(f"<p style='text-align:center'>{movie['title']}</p>",unsafe_allow_html=True)
                # This was missing movie id reference - added for completeness although not requested
                # mid=movie["movie_id"] 
    else:
        st.write("Trending data not available (TMDB key missing or request failed).")

    st.markdown("---")

    # ------------------------------
    # Search + Surprise
    # ------------------------------
    col_search, col_spacer, col_surprise = st.columns([3,1,2])
    with col_search:
        st.subheader("🔍 Search for a Movie")
        selected_movie = st.selectbox("Type to search...", movies["title"].values)
        if st.button("Show Details & Recommendations"):
            st.session_state.mode="search"
            st.session_state.selected_movie=selected_movie
            st.balloons()
    with col_spacer:
        st.markdown("")  # spacer to keep layout
    with col_surprise:
        st.subheader("🎭 Let the Algorithm Decide!")
        if st.button("Surprise Me!"):
            st.session_state.mode="surprise"
            st.session_state.random_movie=get_random_movie()
            st.balloons()

    # ------------------------------
    # Movie Display
    # ------------------------------
    if st.session_state.mode:
        if st.session_state.mode=="search":
            movie_title=st.session_state.selected_movie
            movie_row=movies[movies["title"]==movie_title].iloc[0]
            movie_id=movie_row.movie_id
        else:
            random_data=st.session_state.random_movie
            movie_title=random_data["title"]
            movie_id=random_data["movie_id"]
        update_history(movie_id)
        details=get_movie_details(movie_id)
        trailer_url=fetch_trailer(movie_id)
        st.markdown("<hr>",unsafe_allow_html=True)
        st.markdown(f"<h2>🎬 <span style='color:#FF4B4B'>{movie_title}</span></h2>", unsafe_allow_html=True)

        # Poster + Like
        col_left, col_right = st.columns([1,2])
        with col_left:
            poster = fetch_poster(movie_id)
            if poster:
                st.image(poster,use_container_width=True)
            # like button
            like_key=f"like_detail_{movie_id}"
            like_text = "❤️ Liked" if movie_id in st.session_state.wishlist else "🤍 Like"
            if st.button(like_text, key=like_key):
                toggle_wishlist_by_id(movie_id)
        with col_right:
            if details:
                st.markdown(f"**Rating:** {details.get('rating','N/A')} ⭐")
                st.markdown(f"**Votes:** {details.get('vote_count','N/A')}")
                st.markdown(f"**Runtime:** {details.get('runtime','N/A')} mins")
                st.markdown(f"**Genres:** {details.get('genres','N/A')}")
                st.markdown(f"**Director:** {details.get('director','N/A')}")
                st.markdown("### Overview")
                st.write(details.get("overview","N/A"))
                if details.get("cast"):
                    st.markdown("### Cast")
                    cast_cols = st.columns(len(details["cast"]))
                    for idx, actor in enumerate(details["cast"]):
                        with cast_cols[idx]:
                            if actor.get("profile"):
                                st.image(actor["profile"], use_container_width=True)
                            st.caption(f"{actor.get('name')} as {actor.get('character')}")
            if trailer_url:
                with st.expander("Watch Trailer"):
                    st.video(trailer_url)

    # ------------------------------
    # Recommendations
    # ------------------------------
    if st.session_state.mode:
        st.markdown("---")
        st.subheader("🚀 Recommended Movies")
        recs=recommend(movie_title)
        if recs:
            for start in range(0,len(recs),3):
                row=recs[start:start+3]
                cols=st.columns(3)
                for i, rec in enumerate(row):
                    with cols[i]:
                        st.image(rec["poster"], use_container_width=True)
                        st.markdown(f"<p style='text-align:center'><b>{rec['title']}</b></p>",unsafe_allow_html=True)
                        rec_mid = rec["movie_id"]
                        rec_key=f"like_rec_{rec_mid}"
                        like_text = "❤️ Liked" if rec_mid in st.session_state.wishlist else "🤍 Like"
                        if st.button(like_text, key=rec_key):
                            toggle_wishlist_by_id(rec_mid)
                        if rec.get("trailer"):
                            with st.expander("Trailer"):
                                st.video(rec["trailer"])
        else:
            st.write("No recommendations available for this movie.")

    # ------------------------------
    # Sidebar: Recently Viewed + Wishlist
    # ------------------------------
    with st.sidebar:
        st.header("🕒 Recently Viewed")
        if st.session_state.history:
            for i, hist_id in enumerate(reversed(st.session_state.history)):
                try:
                    row = movies[movies["movie_id"]==hist_id].iloc[0]
                    hist_title = row["title"]
                    hist_poster = fetch_poster(hist_id)
                    with st.container():
                        if hist_poster:
                            st.image(hist_poster, width=100)
                        if st.button(hist_title, key=f"hist_{hist_id}_{i}"):
                            st.session_state.selected_movie=hist_title
                            st.session_state.mode="search"
                            safe_rerun()
                except:
                    continue
        else:
            st.write("No history yet.")

        st.markdown("---")
        st.header("❤️ Wishlist")
        if st.session_state.wishlist:
            for i, mid in enumerate(reversed(st.session_state.wishlist)):
                try:
                    row = movies[movies["movie_id"] == mid].iloc[0]
                    title = row["title"]
                    poster = fetch_poster(mid)
                    with st.container():
                        if poster:
                            st.image(poster, width=100)
                        if st.button(title, key=f"wishlist_{mid}_{i}"):
                            st.session_state.selected_movie = title
                            st.session_state.mode = "search"
                            safe_rerun()
                except:
                    continue
        else:
            st.write("No movies yet in wishlist ❤️")

    # ------------------------------
    # Floating Chatbot Icon (link to chat anchor)
    # ------------------------------
    st.markdown(
        """
        <style>
        /* Floating chat icon */
        #floating-chat {
            position: fixed;
            bottom: 25px;
            right: 25px;
            width: 64px;
            height: 64px;
            background-color: #FF4B4B;
            color: white;
            border-radius: 50%;
            display:flex;
            align-items:center;
            justify-content:center;
            font-size:28px;
            z-index:9999;
            box-shadow: 0 6px 20px rgba(0,0,0,0.25);
            cursor: pointer;
            text-decoration: none;
        }
        #chat-anchor { position: absolute; top: -120px; }
        /* Small responsive adjustments */
        @media (max-width: 600px) {
            #floating-chat { right: 15px; bottom: 15px; width:56px; height:56px; font-size:24px; }
        }
        </style>

        <a href="#chatbox" id="floating-chat">💬</a>
        """,
        unsafe_allow_html=True
    )

    # Anchor target for link
    st.markdown('<div id="chatbox"></div>', unsafe_allow_html=True)

    # ------------------------------
    # Chatbot Logic (simple rule-based + integration hooks)
    # ------------------------------
    def bot_get_response(user_input):
        text = user_input.strip()
        l = text.lower()

        # Basic canned responses
        # FIX: Changed the canned response for greetings to break the loop.
        if l == "hi" or l == "hello" or l == "hey":
            return "Hello! I'm your MovieFlix Assistant. You can search for a movie (e.g., 'search for The Matrix') or ask for trending movies."
        if l in ["what movies are playing?", "what movies are playing", "show playing movies"]:
            # try to list trending
            trending = get_trending_movies()
            if trending:
                titles = ", ".join([t["title"] for t in trending])
                return f"Here are some movies currently trending: {titles}"
            else:
                return "Sorry, couldn't fetch trending movies right now."
        if "recommend a comedy" in l or "recommend a comedy movie" in l:
            # try to pick a comedy from dataset (best-effort)
            try:
                com = movies[movies["title"].str.contains("com", case=False, na=False)].sample(1).iloc[0]
                return f"Try watching '{com['title']}'"
            except:
                return "You might enjoy 'The Big Lebowski'!"
        if l.startswith("search for"):
            movie = text[len("search for"):].strip()
            if movie:
                # try to recommend similar movies if exact title exists
                if movie in movies["title"].values:
                    recs = recommend(movie)
                    if recs:
                        titles = ", ".join([r["title"] for r in recs])
                        return f"Similar to '{movie}': {titles}"
                    else:
                        return f"Couldn't find similar movies for '{movie}'."
                else:
                    # try fuzzy: find top match by startswith or contains
                    candidates = movies[movies["title"].str.contains(movie, case=False, na=False)]
                    if not candidates.empty:
                        match = candidates.iloc[0]["title"]
                        recs = recommend(match)
                        if recs:
                            titles = ", ".join([r["title"] for r in recs])
                            return f"Showing movies similar to '{match}': {titles}"
                        else:
                            return f"Found '{match}' but couldn't build recommendations."
                    return f"Sorry, I couldn't find a movie named '{movie}'."
        if l.startswith("recommend similar to"):
            movie = text[len("recommend similar to"):].strip()
            if movie in movies["title"].values:
                recs = recommend(movie)
                if recs:
                    titles = ", ".join([r["title"] for r in recs])
                    return f"Recommendations similar to '{movie}': {titles}"
                else:
                    return f"No recommendations found for '{movie}'."
            else:
                return f"I can't find '{movie}' in my list."
        if l in ["contact", "contact us", "how to contact"]:
            return "Please email us at support@movieflix.com"

        # default
        return "I'm sorry, I didn't understand that. Please contact us at support@movieflix.com"

    # ------------------------------
    # Chat UI (expander at bottom of page)
    # ------------------------------
    st.markdown("<br>", unsafe_allow_html=True)
    with st.expander("💬 MovieFlix Assistant — Chat with me", expanded=False):
        # show chat history
        for role, msg in st.session_state.chat_history:
            if role == "bot":
                with st.chat_message("assistant"):
                    st.markdown(msg)
            else:
                with st.chat_message("user"):
                    st.markdown(msg)

        # chat input
        user_text = st.chat_input("Type your message...")

        if user_text:
            # append user message
            st.session_state.chat_history.append(("user", user_text))
            # get bot response
            bot_reply = bot_get_response(user_text)
            st.session_state.chat_history.append(("bot", bot_reply))
            # rerun so messages show immediately
            safe_rerun()

    # ------------------------------
    # Footer
    # ------------------------------
    st.markdown("<hr>",unsafe_allow_html=True)
    st.markdown("<p style='text-align:center;color:#999;'>MovieFlix © Harshit</p>",unsafe_allow_html=True)